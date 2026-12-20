# Локальные модели для контейнера Agrobot

Профиль подключает штатный `LocalStudio` к готовым файлам. Проверка манифеста выполняется до импорта движков. При отсутствии или подмене файла запуск голосового профиля прекращается. Автоматической загрузки весов и перехода к внешнему провайдеру нет.

## Подготовка

На хосте нужен Linux x86-64 с доступом контейнера к NVIDIA GPU, поддержкой CUDA 12 и совместимым драйвером. Нужны Docker Compose 2.40 или новее и настроенный [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Python 3.11 и зависимости устанавливаются в образ. Для предварительной проверки на хосте подойдёт Python 3.11 с одной стандартной библиотекой.

Используется закреплённое колесо llama-cpp-python 0.3.37 cu125 для glibc 2.35+ из [списка CUDA-зависимостей](../../cloud/infra/cuda-requirements.txt). Дистрибутив [piper-tts 1.9.2](https://pypi.org/project/piper-tts/1.9.2/) предоставляет [модуль piper_tts](https://github.com/OHF-Voice/piper1-gpl/blob/v1.9.2/src/piper_tts/__init__.py). Версии движков взяты из [контракта проекта](../../agrobot/release_contract.py). Фактическое окружение сервера не проверено.

Подготовь отдельный каталог вне Git и контекста сборки. Сохрани имена и содержимое файлов без преобразования, включая JSON. Подключи его к контейнеру по пути `/models` только для чтения. Исключи изменение файлов на стороне хоста во время работы.

| Локальный путь относительно `/models` | Источник |
| --- | --- |
| `Qwen3-4B-Q4_K_M.gguf` | [Qwen3 4B Q4_K_M](https://huggingface.co/Qwen/Qwen3-4B-GGUF/tree/bc640142c66e1fdd12af0bd68f40445458f3869b) |
| `whisper-large-v3/` | [Systran faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) — только `model.bin`, `config.json`, `tokenizer.json`, `preprocessor_config.json` и `vocabulary.json` |
| `voices/ru_RU-irina-medium.onnx` и `voices/ru_RU-irina-medium.onnx.json` | [Ирина](https://huggingface.co/rhasspy/piper-voices/tree/c6f97394e50f7b497d4c739188a49a0f1b532767/ru/ru_RU/irina/medium) |
| `voices/ru_RU-dmitri-medium.onnx` и `voices/ru_RU-dmitri-medium.onnx.json` | [Дмитрий](https://huggingface.co/rhasspy/piper-voices/tree/c6f97394e50f7b497d4c739188a49a0f1b532767/ru/ru_RU/dmitri/medium) |

[Манифест](models.sha256) содержит десять SHA-256 из [штатной Studio](../../cloud/studio/runtime.py). Ниже использованы закреплённые версии всех трёх источников. Для скачивания нужны `curl`, доступ к Hugging Face и примерно 5,7 ГБ свободного места под файлы. Отдельно оставь место под образы Docker.

## Загрузка моделей

Выполни команды в терминале Linux из корня репозитория. Если `$HOME/agrobot-models` уже существует, блок остановится до записи. Для готового набора переходи к проверке. Для новой загрузки выбери пустой путь вне репозитория и укажи его также в блоке запуска.

```sh
export AGROBOT_MODELS="$HOME/agrobot-models"
(
  set -eu
  umask 022
  mkdir "$AGROBOT_MODELS"
  cd "$AGROBOT_MODELS"
  mkdir whisper-large-v3 voices
  hf=https://huggingface.co
  qwen=bc640142c66e1fdd12af0bd68f40445458f3869b
  whisper=edaa852ec7e145841d8ffdb056a99866b5f0a478
  piper=c6f97394e50f7b497d4c739188a49a0f1b532767
  model=Qwen3-4B-Q4_K_M.gguf
  curl -fL --retry 3 -o "$model" "$hf/Qwen/Qwen3-4B-GGUF/resolve/$qwen/$model"
  for file in model.bin config.json preprocessor_config.json tokenizer.json vocabulary.json
  do
    curl -fL --retry 3 -o "whisper-large-v3/$file" \
      "$hf/Systran/faster-whisper-large-v3/resolve/$whisper/$file"
  done
  for voice in irina dmitri
  do
    for file in "ru_RU-$voice-medium.onnx" "ru_RU-$voice-medium.onnx.json"
    do
      curl -fL --retry 3 -o "voices/$file" \
        "$hf/rhasspy/piper-voices/resolve/$piper/ru/ru_RU/$voice/medium/$file"
    done
  done
)
```

При ошибке загрузки проверь доступность источника и повтори загрузку повреждённого файла. Не меняй контрольные суммы ради запуска. Используй обычные файлы без символических ссылок. Служебные каталоги загрузчиков оставь за пределами каталога Whisper.

## Проверка и запуск

Задай абсолютный путь к подготовленному каталогу. Процессу с UID 10001 нужно право чтения всех десяти файлов и прохода по родительским каталогам. Используй новый проект, отдельный от обычного веб-стенда. Для этой сборки зарезервирован порт 8765. Команды предназначены для хоста с NVIDIA. Вариант с реальными моделями требует проверки на таком хосте.

```sh
nvidia-smi
export AGROBOT_MODELS="$HOME/agrobot-models"
export COMPOSE_PROJECT_NAME=agrobot-voice-lab
python3 -B -m containers.voice --check "$AGROBOT_MODELS" &&
docker compose -f compose.yaml -f compose.pbx.yaml -f compose.voice.yaml config -q &&
docker compose -f compose.yaml -f compose.pbx.yaml -f compose.voice.yaml up -d --build --wait --wait-timeout 420
```

При расхождении хешей или состава каталога Whisper предварительная проверка завершается с кодом 2. Проверка повторяется при загрузке приложения. Сборка воспроизводит подключение браузерной трубки из `cloud/studio/serve.py` в слое образа. Qwen использует три слота. Локальный сервис на GPU запускается в одном процессе.

Открывай [редактор](http://127.0.0.1:8765/) и [трубку](http://127.0.0.1:8765/phone-test/) именно по адресу 127.0.0.1. WebSocket проверяет точный Host и Origin. Для пробы выбери установленный голос, опубликуй учебную кампанию и импортируй вымышленный номер. На странице трубки зарегистрируй этот же номер. Подтверди, что доступны ASR, LLM, TTS, учебный режим и браузерная трубка. Проверь начало и прерывание реплики, оба направления звука и корректное завершение внутреннего разговора. Наружный набор исключён. Для остановки используй те же три файла и то же имя проекта.

```sh
docker compose -f compose.yaml -f compose.pbx.yaml -f compose.voice.yaml down
```

[LocalStudio](../../agrobot/api_studio.py) использует два распознавателя Whisper с CUDA FP16 и выгружает слои Qwen на GPU. Проверь доступность CUDA-библиотек и запас видеопамяти. При ошибке загрузки проверь версию драйвера, GPU offload и совместимость CPU с колесом. Облачный стенд отдельно собирает [библиотеку AVX2](../../cloud/infra/build_cpu.sh) и подключает её через Bubblewrap. В этом профиле подмены библиотек нет.

Поддерживается только Qwen3 4B. Вариант 14B требует другой сборки, поскольку [обычный загрузчик](../../agrobot/qwen.py) сверяет хеш 4B. Профиль использует только внутренний телефонный мост. Проверка файлов не подтверждает работоспособность распознавания, синтеза и звонков. Проверь их отдельно на изолированном стенде с разрешёнными учебными данными.
