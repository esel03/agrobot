#!/usr/bin/env python3
"""One offline inference job per process. No agents, account files or downloads."""
import argparse
import ctypes as C
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
from threading import Event
from time import perf_counter
import wave


ROOT = Path("/srv/agrobot")
MODELS = ROOT / "models"
CORPUS_SHA256 = "b6c689d947398400f208b288fd1bcf556890ce45e874bcba23d311f4740556a3"
MIB = 1024 ** 2


class CheckError(Exception):
    """Public, non-sensitive diagnostic."""


def require(value, message):
    if not value:
        raise CheckError(message)


def elapsed(started):
    return round(1000 * (perf_counter() - started))


def process_vram():
    # NVML may expose host PIDs outside the container's own PID namespace.
    # Never attribute another process's GPU use to this job.
    try:
        text = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory",
             "--format=csv,noheader,nounits"], timeout=5, text=True,
            stderr=subprocess.DEVNULL,
        )
        values = [int(v) for line in text.splitlines() if "," in line
                  for p, v in [line.split(",", 1)]
                  if p.strip() == str(os.getpid()) and v.strip().isdigit()]
        return sum(values) if values else None
    except (OSError, subprocess.SubprocessError):
        return None


class GPU:
    """Sample CUDA driver memory around loading and inference on one visible GPU."""
    def __init__(self, report):
        self.driver = C.CDLL("libcuda.so.1")
        self.call("cuInit", 0)
        device, name = C.c_int(), C.create_string_buffer(128)
        self.call("cuDeviceGet", C.byref(device), 0)
        self.call("cuDeviceGetName", name, C.sizeof(name), device)
        self.context = C.c_void_p()
        self.call("cuDevicePrimaryCtxRetain", C.byref(self.context), device)
        self.start_free, total = self.memory()
        self.start_process = process_vram()
        report.update(gpu=name.value.decode(errors="replace"), gpu_total_mib=total // MIB,
                      gpu_free_before_mib=self.start_free // MIB)

    def call(self, operation, *args):
        status = getattr(self.driver, operation)(*args)
        require(status == 0, f"{operation} failed with CUDA status {status}")

    def memory(self):
        self.call("cuCtxSetCurrent", self.context)
        self.call("cuCtxSynchronize")
        free, total = C.c_size_t(), C.c_size_t()
        self.call("cuMemGetInfo_v2", C.byref(free), C.byref(total))
        return free.value, total.value

    def verify(self, report, minimum):
        free, _ = self.memory()
        delta = (self.start_free - free) // MIB
        current = process_vram()
        report["gpu_delta_mib"] = delta
        if current is not None:
            report["process_gpu_mib"] = current
        if current is not None and self.start_process is not None:
            delta = current - self.start_process
            report["process_gpu_delta_mib"] = delta
            report["gpu_evidence"] = "process_vram"
        else:
            report["gpu_evidence"] = "device_vram"
        require(delta >= minimum, "insufficient measured GPU allocation")


def run_product(path, gpu, report):
    # Load the reviewed 4B implementation unmodified, including its weight hash
    # check, schema generator, parser and final semantic validator.
    directory = Path(__file__).resolve().parent
    case_file = directory / "cases_v2.py"
    require(hashlib.sha256(case_file.read_bytes()).hexdigest() == CORPUS_SHA256,
            "unexpected 21-case corpus")
    sys.path[:0] = [str(ROOT / "code"), str(directory)]
    from agrobot import local_dialogue, qwen, understanding
    from cases_v2 import cases

    for module in (local_dialogue, qwen, understanding):
        require(Path(module.__file__).resolve().parent == ROOT / "code/agrobot",
                "unexpected product module")
    require(len(cases) == len({row[0] for row in cases}) == 21, "bad corpus inventory")
    start = perf_counter()
    if report["job"] == "4b":
        backend = qwen.load_qwen(path, gpu_layers=-1)
        expected_model, expected_sha = qwen.MODEL, qwen.WEIGHTS
    else:
        import llama_cpp
        from threading import Lock
        expected_sha = {
            "compare14b": "500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0",
            "compare32b": "efd971561896866f0e910cce52761ca77b1b138090c7f15fe284676d57d1f689"}[report["job"]]
        expected_model = path.stem
        with path.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == expected_sha, "weight mismatch")
        class Comparison:
            # Same real llama.cpp decoding path, independent weights and identity.
            generate_structured = qwen._Qwen.generate_structured
            def __init__(self):
                self._lock = Lock()
                self._llama = llama_cpp.Llama(model_path=str(path), n_ctx=4096, n_batch=128,
                                              n_gpu_layers=-1, verbose=False)
                self._grammar = llama_cpp.LlamaGrammar.from_json_schema
                self._criteria = llama_cpp.StoppingCriteriaList
            def capabilities(self):
                return dict(available=True, model=expected_model, version=expected_sha)
        backend = Comparison()
    llm = local_dialogue.LocalLLM(backend)
    cap = llm.capabilities()
    require(cap["available"] and cap["model"] == expected_model and cap["version"] == expected_sha,
            "unexpected model")
    report.update(model=cap["model"], sha256=cap["version"], load_ms=elapsed(start))
    # Count completed native-backed calls without replacing any method or response.
    generation_code = backend._llama.create_completion.__func__.__code__
    completions = []
    def observe(frame, event, result):
        if (event == "return" and frame.f_code is generation_code and isinstance(result, dict)
                and result.get("choices") and result.get("usage", {}).get("completion_tokens", 0) > 0):
            completions.append(result["usage"]["completion_tokens"])
    times, failed, rejected = [], [], []
    for tag, text, targets, expected in cases:
        request = understanding.request_for(text, "", targets)
        start = perf_counter()
        try:
            sys.setprofile(observe)
            try:
                answer = llm.generate(request, Event())
            finally:
                sys.setprofile(None)
            require(len(completions) == len(times) + 1, "expected exactly one completion")
            actual = understanding.validate(answer, text, targets)
        except (ValueError, KeyError, TypeError):
            rejected.append(tag)
        else:
            kind = targets[next(iter(expected))].kind if expected else "clarify"
            items = {row["target"]: row["fields"] for row in actual["items"]}
            if actual["kind"] != kind or json.dumps(items, sort_keys=True) != json.dumps(expected, sort_keys=True):
                failed.append(tag)
        times.append(elapsed(start))
    score = 21 - len(failed) - len(rejected)
    report.update(cases=21, generations=len(completions), correct=score, mismatches=failed, rejected=rejected,
                  median_ms=statistics.median(times), p90_ms=sorted(times)[math.ceil(.9 * len(times)) - 1])
    gpu.verify(report, path.stat().st_size // (3 * MIB))
    return score == 21


def standalone(size, path, gpu, report):
    # These two comparison models never pass through the product model registry.
    import llama_cpp
    require(llama_cpp.llama_supports_gpu_offload(), "llama.cpp has no GPU offload")
    start = perf_counter()
    llm = llama_cpp.Llama(model_path=str(path), n_ctx=2048, n_batch=128,
                         n_gpu_layers=-1, verbose=False)
    params = llm._model.n_params()
    report.update(model=path.stem, load_ms=elapsed(start), parameters=params)
    low, high = (13, 16) if size == "14b" else (30, 35)
    require(llm.metadata.get("general.architecture") == "qwen3"
            and str(llm.metadata.get("general.file_type")) == str(llama_cpp.LLAMA_FTYPE_MOSTLY_Q4_K_M)
            and low * 10**9 <= params < high * 10**9, "unexpected GGUF architecture, size or quantization")
    # Only the two field types are constrained. The oracle is not sent to the model.
    schema = {"type": "object", "properties": {"crop": {"type": "string"}, "bags": {"type": "integer"}},
              "required": ["crop", "bags"], "additionalProperties": False}
    grammar = llama_cpp.LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
    prompt = ("<|im_start|>system\nИзвлеки последнюю действующую заявку. Верни JSON. "
              "Поле crop — название культуры по-русски в именительном падеже, "
              "bags — число мешков. /no_think<|im_end|>\n"
              "<|im_start|>user\nЗаказал двенадцать мешков овса. Исправляю заказ. "
              "Вместо овса нужна пшеница, всего семь мешков.<|im_end|>\n"
              "<|im_start|>assistant\n<think>\n\n</think>\n\n")
    tokens = llm.tokenize(prompt.encode(), add_bos=False, special=True)
    start = perf_counter()
    response = llm.create_completion(prompt=tokens, temperature=0, grammar=grammar,
                                     stop=["<|im_end|>"], max_tokens=96)
    report["generation_ms"] = elapsed(start)
    gpu.verify(report, path.stat().st_size // (3 * MIB))
    choice, = response["choices"]
    report.update(finish=choice["finish_reason"], generated_tokens=response["usage"]["completion_tokens"])
    try:
        data = json.loads(choice["text"], object_pairs_hook=list)
        fields = dict(data)
        return (choice["finish_reason"] == "stop" and len(data) == 2 and set(fields) == {"crop", "bags"}
                and type(fields["bags"]) is int and fields["bags"] == 7
                and isinstance(fields["crop"], str) and fields["crop"].strip().casefold() == "пшеница")
    except (TypeError, ValueError):
        return False


def words(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


def word_error_rate(expected, actual):
    prev = list(range(len(actual) + 1))
    for i, a in enumerate(expected, 1):
        row = [i]
        for j, b in enumerate(actual, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (a != b)))
        prev = row
    return prev[-1] / len(expected)


def transcribe(wav, gpu, report):
    from faster_whisper import WhisperModel
    path = MODELS / "whisper-large-v3"
    require(all((path / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")),
            "incomplete local Whisper model")
    require(wav.is_file() and wav.suffix.lower() == ".wav", "local WAV required")
    with wave.open(str(wav), "rb") as src:
        duration = src.getnframes() / src.getframerate()
        require(0 < duration <= 300 and src.getcomptype() == "NONE", "expected up to 300 seconds of PCM WAV")
    ref = wav.with_suffix(".txt")
    expected = words(ref.read_text(encoding="utf-8-sig")) if ref.is_file() else None
    if expected is not None:
        require(0 < len(expected) <= 3000, "invalid reference transcript")
    start = perf_counter()
    model = WhisperModel(str(path), device="cuda", device_index=0, compute_type="float16", local_files_only=True)
    require(model.model.device == "cuda", "Whisper did not select CUDA")
    report.update(model=path.name, load_ms=elapsed(start), audio_s=round(duration, 3))
    start = perf_counter()
    segments, info = model.transcribe(str(wav), beam_size=5, condition_on_previous_text=False)
    segments = list(segments)  # faster-whisper decodes lazily.
    actual = words(" ".join(s.text for s in segments))
    report.update(generation_ms=elapsed(start), language=info.language, words=len(actual),
                  segments=len(segments), reference=expected is not None)
    gpu.verify(report, 512)
    if not actual or not any(c.isalpha() for w in actual for c in w):
        return False
    if expected is not None:
        wer = word_error_rate(expected, actual)
        report["wer"] = round(wer, 4)
        return wer <= .35
    report["scope"] = "speech_detected_only"
    return len(actual) >= 2 and any(s.no_speech_prob < .5 and s.avg_logprob > -1 for s in segments)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=("4b", "14b", "32b", "whisper", "compare14b", "compare32b"))
    parser.add_argument("wav", type=Path, nargs="?")
    args = parser.parse_args()
    if args.wav and args.job != "whisper":
        parser.error("WAV is only valid for whisper")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ["CUDA_VISIBLE_DEVICES"] = os.environ.get("CUDA_VISIBLE_DEVICES", "0").split(",")[0]
    report = {"job": args.job, "ok": False}
    start = perf_counter()
    try:
        gpu = GPU(report)
        if args.job == "whisper":
            ok = transcribe(args.wav or MODELS / "sample.wav", gpu, report)
        else:
            size = args.job.removeprefix("compare")
            path = MODELS / f"Qwen3-{size.upper()}-Q4_K_M.gguf"
            require(path.is_file(), "missing GGUF")
            ok = run_product(path, gpu, report) if args.job in ("4b", "compare14b", "compare32b") else standalone(args.job, path, gpu, report)
        report["ok"] = ok
        code = 0 if ok else 2
    except Exception as exc:
        report["error"] = str(exc) if isinstance(exc, CheckError) else type(exc).__name__
        code = 1
    report["elapsed_ms"] = elapsed(start)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
