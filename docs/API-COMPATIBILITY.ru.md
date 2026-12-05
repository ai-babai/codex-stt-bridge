# Совместимость внутреннего Codex Desktop API

[English](API-COMPATIBILITY.md) | **Русский**

## Статус

Используемый endpoint транскрибации не является публичным OpenAI API. Контракт
восстановлен по поведению Codex Desktop и реализации
[`anthnykr/codex-voice`](https://github.com/anthnykr/codex-voice). Последовательность
refresh соответствует официальному протоколу
[`codex app-server`](https://github.com/openai/codex/blob/ceb2ffb793b7b990b435e70b4d71ee86eba823c4/codex-rs/app-server/README.md#initialization).

Нельзя рассчитывать на версионирование, changelog или обратную совместимость.

## Проверенная матрица

Bridge 0.2.2 проверен 05.12.2026:

- macOS 15.8.1 и BB 0.51.0 с плагином 0.1.1 распознали синтетические
  русские WebM/Opus и M4A/AAC через настроенный голосовой сервис BB.
- На Linux ARM64 и x86_64 прошли установка wheel и граничные проверки
  на Python 3.11.
- На нативном Windows 11 x64 прошли установка wheel, проверка каналов app-server
  и отмены записи в BB на Python 3.14 и Node.js 22 с тестовыми ответами.

В проверках 0.2.2 на macOS использовалась действующая OAuth-сессия.
Истечение токена имитировали в граничных сценариях. Ниже приведена предыдущая
проверка живого OAuth refresh.

| Компонент | Проверенная версия/форма |
| --- | --- |
| Bridge | `0.2.1` |
| Codex CLI | `0.145.0`, ChatGPT OAuth |
| Hermes Agent | `0.19.0`, upstream tag `v2026.7.20` |
| Server | Ubuntu 24.04, Python 3.12 |
| Input | Telegram OGG/Opus |
| Upstream reference | `anthnykr/codex-voice@ee4570c4ea71` |
| App-server protocol | `openai/codex@ceb2ffb793b7` |

Установка собранного пакета дополнительно проверена на Python 3.11. Эта
матрица не означает, что внутренний endpoint гарантированно совместим со всеми
следующими версиями.

Дополнительная проверка интеграции `2026-10-29`: macOS 15.8.1, Python 3.13.2,
bridge 0.2.1, Codex CLI 0.165.0 и BB 0.48.0 с необязательным BB-плагином 0.1.0.
Через выбранный голосовой сервис BB проверены синтетические русские записи
WebM/Opus и WAV. Это проверка транскрибации; refresh истёкшего токена с новой
версией CLI принудительно не вызывался. Контракт endpoint ниже не менялся.

## Текущий контракт

| Часть | Текущее значение |
| --- | --- |
| Method | `POST` |
| URL | `https://chatgpt.com/backend-api/transcribe` |
| Authorization | `Bearer <tokens.access_token>` |
| Account header | `ChatGPT-Account-Id: <tokens.account_id>` |
| Originator | `Codex Desktop` |
| Body | `multipart/form-data` |
| File field | `file` |
| Success response | JSON object with string field `text` |
| OAuth refresh | Stdio-handshake Codex app-server в выбранном профиле с файловым хранилищем. Bridge повторяет запрос один раз после смены токена того же аккаунта. |

Bridge поддерживает только `cli_auth_credentials_store = "file"`. Keyring
является хорошим общим выбором для Codex CLI, но текущий внутренний endpoint
нельзя вызвать без bearer token, а bridge не должен пытаться извлекать его из
OS keychain обходным способом.

Все изменяемые request constants находятся в
`src/codex_stt_bridge/constants.py`.

Путь выбирается по порядку `--auth-path`, `CODEX_AUTH_PATH`,
`$CODEX_HOME/auth.json`, `~/.codex/auth.json`. После HTTP 401 файл с другим
именем снова доступен, когда его токен обновится вне bridge.

## Основные точки возможной поломки

### Endpoint

Возможны новый hostname, path, API version или переход на другой transport.
Bridge специально запрещает отправлять credential headers на hostname,
отличный от `chatgpt.com`, и не следует HTTP redirects. Если endpoint начнёт
перенаправлять запросы, интеграция должна явно остановиться до проверки нового
URL.

### Авторизация

Может измениться:

- структура `~/.codex/auth.json`;
- название `access_token` или `account_id`;
- обязательный scope;
- формат account header;
- необходимость cookie, device binding или proof token;
- способ обновления через Codex app-server.

Не следует обходить новый auth-контроль копированием browser cookies.

Если file-based auth исчезнет или перестанет поддерживаться, это breaking
change. Безопасный результат — явная ошибка и отключение STT provider.

### Multipart

Может измениться:

- имя поля `file`;
- список MIME types;
- лимит размера;
- обязательные дополнительные поля;
- необходимость предварительной конвертации.

### Ответ

Поле `text` может быть переименовано или заменено потоковым ответом,
сегментами либо вложенной структурой. Ответ ограничен 1 MiB; превышение и
пустой транскрипт считаются ошибкой.

### Client identity

Backend может начать строго проверять `originator`, версию Codex Desktop,
`User-Agent`, OS или другие заголовки.

## Значение HTTP-ошибок

Это диагностические гипотезы, а не гарантированный публичный контракт:

| Статус | Сначала проверить |
| ---: | --- |
| 400 | multipart, MIME type, новые обязательные поля |
| 401 | срок OAuth; прошёл ли `account/read` refresh |
| 403 | entitlement, account header, новая client attestation |
| 404 | endpoint/path изменился |
| 413 | серверный лимит размера |
| 415 | MIME type или поддерживаемый контейнер изменился |
| 429 | rate limit; не добавлять агрессивные retry |
| 5xx | временная проблема backend или несовместимость |

## Безопасная процедура обновления

1. Убедиться, что обычный Codex Desktop всё ещё распознаёт голос.
2. Проверить свежие изменения в `anthnykr/codex-voice` и Codex CLI.
3. Использовать короткое собственное неперсональное аудио.
4. В диагностике сохранять только:
   - UTC timestamp;
   - версию bridge и Codex CLI;
   - HTTP status;
   - exit code;
   - длину транскрипта.
5. Не сохранять request headers, auth JSON, audio bytes, response body или
   текст транскрипта.
6. Менять constants и parser минимально.
7. Проверить standalone CLI.
8. Проверить command dispatch настроенного агента.
9. Проверить новое входящее голосовое сообщение.
10. Обновить этот документ и `CHANGELOG.md`.

## Когда прекратить использование

Отключить provider и оставить агента в text-only режиме, если backend требует:

- browser cookies;
- обход device attestation;
- передачу токенов третьему домену;
- модификацию Codex auth-файла вручную;
- неясный или небезопасный credential flow.
