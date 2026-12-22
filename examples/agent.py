"""Integrate an existing SDK without rewriting its tools or response parser."""
from l1_portable.batch import fanout


def ask_same_material(stream_text, *, material, questions, mode="direct", parallel=4):
    """Bind stream_text to one user, model, task, system prompt and tools.

    stream_text(material, question) must yield answer-text chunks and own
    its timeout, cleanup and error handling. For a richer SDK, invoke ready
    in its cache-ready callback, and return the SDK's own result instead.
    """
    questions = tuple(questions)
    if not material or not all(isinstance(q, str) and q.strip() for q in questions):
        raise ValueError("use nonempty material and questions")

    def run(i, ready):
        parts = []
        for text in stream_text(material, questions[i]):
            if text:
                if not parts:
                    ready()
                parts.append(text)
        if not parts:
            raise ValueError("empty response")
        return "".join(parts)

    return fanout(len(questions), run, mode=mode, parallel=parallel, wait_seconds=3.5)
