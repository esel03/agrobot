# Облачный стенд

Скрипты рассчитаны на пустой изолированный каталог `/srv/agrobot` одноимённого непривилегированного пользователя Linux x86-64 с домашним каталогом по этому пути. Исходники располагаются в `/srv/agrobot/code`. Понадобятся NVIDIA с CUDA 12, доступ к устройствам GPU, Python 3.11 или новее для установки, curl, компилятор C/C++, make, tar, Bubblewrap, libseccomp и разрешённые пользовательские пространства имён. Процессу не нужны ключи провайдеров.

## Подготовка

Следующие команды предназначены для первичной установки. На работающем стенде не пересоздавайте окружения. Загрузка моделей и библиотек требует десятков гигабайт свободного места.

```bash
cd /srv/agrobot
umask 077
mkdir -p bin infra models reports logs jobs
cp -a code/cloud/bin/. bin/
cp -a code/cloud/infra/. infra/
cp code/tests/correction_16000.wav models/sample.wav
cp code/cloud/sample.txt models/sample.txt
python3 -IB infra/python_setup.py
bin/uv pip install --python venv/bin/python -r infra/cuda-requirements.txt
bin/uv venv --python 3.11.17 qa
bin/uv pip install --python qa/bin/python -r code/requirements.txt
bash infra/build_cpu.sh
python3 -IB infra/weights.py
```

Скрипт подготовки CPU собирает библиотеку AVX2 для EPYC без AVX-512. При запуске Bubblewrap подключает её к версии llama.cpp с поддержкой CUDA. Веса скачиваются с закреплённых ревизий Qwen и Systran и проверяются по контрольным суммам. Для ускорения загрузки используйте локальный кэш зависимости только при совпадении контрольной суммы.

## Проверка

```bash
cd /srv/agrobot
bin/sqlite30
bin/infer 4b
bin/infer 14b
bin/infer 32b
bin/infer compare14b
bin/infer compare32b
bin/infer whisper
```

Каждая команда запускается отдельно. Для 14B и 32B обычный режим проверяет один исправленный заказ. Режимы `compare14b` и `compare32b` и штатный режим `4b` проверяют 21 реплику. Успех проверки даёт код 0. Код 2 означает, что ответы не полностью совпали с ожиданиями. Любой иной ненулевой код требует проверки инфраструктуры и журналов. Для голосовой пробы задан диагностический порог WER 35%. Результаты записываются в `reports`, диагностические сообщения в `logs`.

Команда `bin/check` ожидает на стандартном вводе снимок Python-файлов от диспетчера. Для самостоятельного прогона используйте `cloud/bin/engine.py` из корня проекта в изолированной среде. Не выставляйте исполнителя в сеть.
