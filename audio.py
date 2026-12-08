"""Text-to-speech for the Audio Overview. Needs internet (edge-tts, falls back to gTTS)."""
import asyncio

VOICES = {"Host A": "en-US-AndrewNeural", "Host B": "en-US-AriaNeural"}
MAX_TURNS = 32


async def _edge(text, voice):
    import edge_tts

    buf = b""
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            buf += chunk["data"]
    if not buf:
        raise RuntimeError("edge-tts returned no audio")
    return buf


def _gtts(text, tld):
    import io

    from gtts import gTTS

    b = io.BytesIO()
    gTTS(text, lang="en", tld=tld).write_to_fp(b)
    return b.getvalue()


def synthesize(turns):
    """turns: [{'speaker','text'}] -> (mp3_bytes, engine_name). Raises RuntimeError on failure."""
    turns = turns[:MAX_TURNS]
    errors = []
    try:
        async def run():
            return [await _edge(t["text"][:900], VOICES.get(t["speaker"], VOICES["Host A"])) for t in turns]
        return b"".join(asyncio.run(run())), "edge-tts (2 voices)"
    except Exception as e:
        errors.append(f"edge-tts: {e}")
    try:
        parts = [_gtts(t["text"][:900], "com" if t["speaker"] == "Host A" else "co.uk") for t in turns]
        return b"".join(parts), "gTTS (2 accents)"
    except Exception as e:
        errors.append(f"gTTS: {e}")
    raise RuntimeError("Audio could not be generated (needs internet). " + " | ".join(errors))
