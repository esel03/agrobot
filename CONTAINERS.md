# Agrobot в Docker

Локальный стенд для одного владельца на доверенной машине. Веб-редактор, база и внутренняя АТС работают без GPU. Для первой сборки нужен доступ к реестрам образов и пакетов. Используй Linux-контейнеры, Docker Engine 28 или новее и Compose 2.40 или новее. Команды выполняй в каталоге с `compose.yaml`.

| Набор | Что включено | Что остаётся выключенным |
| --- | --- | --- |
| `compose.yaml` | Редактор, API, импорт, просмотр очереди, SQLite и шлюз на 127.0.0.1 | Голос, трубка, учебный режим с моделями, внешний набор |
| + `compose.pbx.yaml` | Изолированный Asterisk, проектный мост и проверка двустороннего PCM | В веб-интерфейсе без моделей голосовой диалог не появляется |
| + `compose.voice.yaml` | Отдельный профиль Linux amd64 с NVIDIA, Whisper, Qwen3 4B, Piper и браузерной трубкой | Требуются внешние веса. Профиль с GPU требует проверки на целевой машине |

Во всех режимах `LOCAL_ONLY`, `executor=None`. Провайдер, автоматический обзвон и внешние SIP-линии не запускаются. Приложение и АТС имеют `network_mode: none`. Входящий HTTP передаётся по Unix-сокету через шлюз. Шлюз работает в отдельной сети bridge, порт публикуется только на 127.0.0.1. У приложения есть проверки Host, Origin и CSRF. В контейнерном стенде нет облачного входа по одноразовой ссылке. Другие процессы на этом компьютере могут обращаться к интерфейсу. Не публикуй его в интернете и не подключай боевую БД.

Подробнее о [поведении двух контуров и настройке условных вопросов](docs/dual-v12/LOCAL_CHANGES.md).

## Быстрый запуск

Выбери одно новое имя проекта и используй его во всех дальнейших командах. Оно определяет имена образов, контейнеров и томов. Если стенд уже создан, укажи его прежнее имя. Если порт занят, задай другой свободный `AGROBOT_PORT` до запуска.

```sh
export COMPOSE_PROJECT_NAME=agrobot-workbench
export AGROBOT_PORT=18787
docker compose -f compose.yaml -f compose.pbx.yaml config -q
docker compose -f compose.yaml -f compose.pbx.yaml up -d --build --wait --wait-timeout 90
docker compose -f compose.yaml -f compose.pbx.yaml ps
```

Открой [локальную страницу](http://127.0.0.1:18787/). При изменении порта замени его в адресе. Для варианта без АТС убери `-f compose.pbx.yaml` и пропусти команды с `pbx` и `probe.py`.

```sh
docker compose -f compose.yaml -f compose.pbx.yaml exec -T app python -IB /opt/tests/smoke.py
docker compose -f compose.yaml -f compose.pbx.yaml exec -T app python -IB - < containers/pbx/probe.py
```

Первая команда читает HTML, скрипт, стили и API. Вторая пропускает два синтетических тона через общий сокет и оба плеча Asterisk Local. Успех требует минимум восьми распознанных кадров по 20 мс в каждую сторону. Не передавай номера. Для диагностики используй `docker compose -f compose.yaml -f compose.pbx.yaml logs --tail 30` в приватном терминале.

При нормальной остановке тома сохраняются. Повтори команду запуска с тем же именем и файлами для возврата к работе. Не добавляй `-v` к `down`.

```sh
docker compose -f compose.yaml -f compose.pbx.yaml down
```

## Резервная копия и восстановление

Данные живут в томе `state`. Главная база расположена в `/state/session.sqlite`, каталоги склада в `/state/.stock-*/catalog.sqlite3`. Тома `ipc` и `handsets` содержат служебные сокеты. Учебный сеанс в памяти не сохраняется. Образ Docker не содержит тома с данными.

Для согласованного снимка заверши учебные диалоги и останови только свой локальный стенд. Утилита блокирует конкурентную работу с томом, использует SQLite Backup API и проверяет целостность, внешние ключи и наличие связанных каталогов. Поддержано до 2 ГиБ суммарно. Требуется место под временную копию. Сохраняй ZIP вне Git, в закрытом зашифрованном хранилище. Сам ZIP без шифрования. Следующие команды рассчитаны на базовый веб-стенд с АТС и выбранным выше именем.

```sh
umask 077
backup_dir=$(mktemp -d "$HOME/agrobot-backup.XXXXXXXX")
docker compose -f compose.yaml -f compose.pbx.yaml down &&
docker compose -f compose.yaml -f compose.pbx.yaml run --rm --no-deps -T --entrypoint python app -IB containers/state.py backup > "$backup_dir/state.zip.partial" &&
unzip -t "$backup_dir/state.zip.partial" &&
mv "$backup_dir/state.zip.partial" "$backup_dir/state.zip" &&
(cd "$backup_dir" && shasum -a 256 state.zip > SHA256SUMS)
```

При любой ошибке не используй частичный файл. Исходный том остаётся на месте. Для восстановления используй только собственный проверенный архив и **новое имя проекта с пустым томом**. Подставь путь к каталогу снимка в переменную `backup_dir`, если открыл другой терминал.

```sh
export COMPOSE_PROJECT_NAME=agrobot-restore-demo
export AGROBOT_PORT=18788
(cd "$backup_dir" && shasum -a 256 -c SHA256SUMS) &&
docker compose -f compose.yaml build &&
docker compose -f compose.yaml run --rm --no-deps -T --entrypoint python app -IB containers/state.py restore < "$backup_dir/state.zip" &&
docker compose -f compose.yaml up -d --no-build --wait --wait-timeout 90
```

Проверь дерево кампаний и контакты в восстановленном стенде. На машине без сети необходимы образы с подходящими именами проекта. Для возврата останови восстановленный проект, затем выбери прежнее имя, порт и исходные файлы Compose. Не перезаписывай старый том. При переходе между вариантами с разными голосами заново выбери поддерживаемый голос менеджера и опубликуй конфигурацию. Обычный веб-стенд по умолчанию использует другие названия голосов.

## Дополнительные проверки для разработчика

Следующие команды создают учебного менеджера и публикуют кампанию. Запускай **только на пустом тестовом томе** в отдельном терминале. Ожидается два контакта после удаления дубля, без запусков очереди и попыток. Для проверки восстановления той же фикстуры можно выполнить `--persist` в восстановленном контейнере.

```sh
export COMPOSE_PROJECT_NAME=agrobot-smoke-$(date +%s)
export AGROBOT_PORT=18790
docker compose up -d --build --wait &&
docker compose exec -T app python -IB /opt/tests/smoke.py --create &&
docker compose down &&
docker compose up -d --no-build --wait &&
docker compose exec -T app python -IB /opt/tests/smoke.py --persist &&
docker compose down
```

Проверка маршрутов браузерной трубки без GPU, микрофона и телефонного вызова выполняется в отдельном образе. В нём проверяются загрузка интерфейса, WebSocket, отклонение постороннего Origin и незарегистрированного номера.

```sh
docker build --target phone-test -f containers/Dockerfile -t agrobot-phone-check:local .
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 agrobot-phone-check:local
```

## Что учитывать при обновлении

- Подробности голосового варианта и файлов моделей приведены в [инструкции для NVIDIA](containers/voice/README.md).
- Сценарий `containers/voice/assemble.py` повторяет подключение телефонных обработчиков из `cloud/studio/serve.py` только внутри сборочного слоя. Если опорная строка изменилась, сборка прерывается. Перед обновлением сверь это сопоставление и хеши моста и плана нумерации в `containers/pbx/Dockerfile`.
- Контексты сборки ограничены списками разрешённых файлов рядом с Dockerfile. Держи модели, записи, базы, ключи и архивы за пределами исходников. Перед распространением образов проверь лицензии входящих зависимостей.
- Изоляция основана на правах UID/GID и Unix-сокетах. АТС первой создаёт общий каталог с UID 10002 и GID 10001, клиент работает от UID 10001. При несовпадении прав проверь, что выбрано новое имя проекта и подключён правильный том. Не ослабляй права старого тома.
