"""TTS backends. Each exposes class Backend with .sr and .tts(text, voice, speed) -> float32 numpy array."""
import importlib
def load(name):
    return importlib.import_module(f"backends.{name}").Backend()
