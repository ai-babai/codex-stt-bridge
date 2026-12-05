"""Internal Codex Desktop compatibility constants.

If the upstream request contract changes, update this file together with
docs/API-COMPATIBILITY.md and CHANGELOG.md.
"""

TRANSCRIPTION_ENDPOINT = "https://chatgpt.com/backend-api/transcribe"
TRANSCRIPTION_HOST = "chatgpt.com"
ORIGINATOR = "Codex Desktop"
MULTIPART_FILE_FIELD = "file"
RESPONSE_TEXT_FIELD = "text"

DEFAULT_TIMEOUT_SECONDS = 90.0
MAX_TIMEOUT_SECONDS = 24 * 60 * 60
DEFAULT_MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024

SUPPORTED_AUDIO_TYPES = {
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}
