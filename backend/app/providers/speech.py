from abc import ABC, abstractmethod


class SpeechProviderError(RuntimeError):
    def __init__(self, message: str, *, public_message: str):
        super().__init__(message)
        self.public_message = public_message


class SpeechConfigurationError(SpeechProviderError):
    pass


class UnsupportedSpeechVoice(ValueError):
    pass


class SpeechProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, voice_id: str) -> bytes: ...

    @abstractmethod
    def available_voices(self) -> list[tuple[str, str]]: ...
