"""Sentence and clause chunker for real-time streaming voice AI.
Pipelining LLM token streams to TTS before the complete response is generated.
"""
from typing import AsyncIterator


class SentenceChunker:
    """Buffers streaming token fragments and emits sentence / clause chunks.

    Rules:
    - Splits on '.', '?', '!', ';', ':' when followed by whitespace or at end of stream.
    - Guards against splitting on decimal numbers (e.g., '1.5', '2.5').
    - Requires at least `min_chunk_len` characters before splitting on punctuation,
      preventing tiny 1-word audio bursts like 'Sure.' when subsequent words are coming.
    - If LLM finishes generating, flush() yields whatever remains (including short sentences).
    - If buffer exceeds `max_chunk_len` without punctuation, splits at the nearest
      whitespace boundary to avoid holding speech indefinitely.
    - Drops empty/whitespace-only chunks.
    """

    SENTENCE_ENDINGS = {".", "?", "!"}
    CLAUSE_ENDINGS = {";", ":"}
    ALL_DELIMITERS = {".", "?", "!", ";", ":"}

    def __init__(self, min_chunk_len: int = 10, max_chunk_len: int = 120):
        self.min_chunk_len = min_chunk_len
        self.max_chunk_len = max_chunk_len
        self.buffer = ""

    def _is_decimal(self, text: str, idx: int) -> bool:
        """Checks if a period at index `idx` is part of a decimal number (e.g. 1.5)."""
        if idx > 0 and idx < len(text) - 1:
            if text[idx] == "." and text[idx - 1].isdigit() and text[idx + 1].isdigit():
                return True
        return False

    def add_token(self, token: str) -> list[str]:
        """Ingests a token fragment and returns any complete chunks."""
        self.buffer += token
        chunks: list[str] = []

        while True:
            # Check for punctuation-based sentence boundaries
            split_idx = -1
            for i, char in enumerate(self.buffer):
                if char in self.ALL_DELIMITERS:
                    # Ignore decimal numbers
                    if self._is_decimal(self.buffer, i):
                        continue

                    # If this is the last character in the buffer, wait for the next token
                    # unless buffer is already sufficiently long or followed by whitespace
                    if i == len(self.buffer) - 1:
                        # Wait for next character to ensure it's not a decimal or abbreviation
                        continue

                    # If followed by whitespace or quotation
                    if self.buffer[i + 1] in {" ", "\n", "\t", '"', "'", "”", "’"}:
                        cand = self.buffer[: i + 1].strip()
                        if len(cand) >= self.min_chunk_len:
                            split_idx = i + 1
                            break

            # If no punctuation boundary found, check max_chunk_len protection
            if split_idx == -1 and len(self.buffer) >= self.max_chunk_len:
                # Find the last whitespace within max_chunk_len
                last_space = self.buffer[: self.max_chunk_len].rfind(" ")
                if last_space > self.min_chunk_len:
                    split_idx = last_space + 1
                else:
                    # Hard cut if no space found
                    split_idx = self.max_chunk_len

            if split_idx != -1:
                chunk = self.buffer[:split_idx].strip()
                self.buffer = self.buffer[split_idx:].lstrip()
                if chunk:
                    chunks.append(chunk)
            else:
                break

        return chunks

    def flush(self) -> list[str]:
        """Flushes remaining text at the end of token generation."""
        rem = self.buffer.strip()
        self.buffer = ""
        if rem:
            return [rem]
        return []


async def chunk_stream(
    token_stream: AsyncIterator[str],
    min_chunk_len: int = 10,
    max_chunk_len: int = 120,
) -> AsyncIterator[str]:
    """Async generator wrapping an async token stream with SentenceChunker."""
    chunker = SentenceChunker(min_chunk_len=min_chunk_len, max_chunk_len=max_chunk_len)
    async for token in token_stream:
        for chunk in chunker.add_token(token):
            yield chunk
    for chunk in chunker.flush():
        yield chunk
