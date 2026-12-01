"""Decode model JSON without inferring missing business data."""
import json
from math import isfinite
import re


class JsonOutputProblem(ValueError):
    def __init__(self, reason, *, line=None, column=None):
        super().__init__(reason)
        self.diagnostic = {"reason": reason}
        if line is not None:
            self.diagnostic.update(line=line, column=column)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise JsonOutputProblem("duplicate_key")
        result[key] = value
    return result


def reject_constant(_):
    raise JsonOutputProblem("invalid_number")


def finite_float(raw):
    value = float(raw)
    if not isfinite(value):
        raise JsonOutputProblem("invalid_number")
    return value


DECODER = json.JSONDecoder(object_pairs_hook=unique_object, parse_constant=reject_constant, parse_float=finite_float)
FENCE = re.compile(r"\A([^\x60]{0,512}?)```(?:json)?[ \t]*\r?\n(.*?)\r?\n```([^\x60]{0,512})\Z", re.I | re.S)
STRUCTURAL_MARKS = str.maketrans("｛｝［］，：", "{}[],:")
ENVELOPE_MARKS = frozenset('{}[]"\x60｛｝［］')
MAX_CONTENT_CHARS = 2 * 1024 * 1024


def is_plain_envelope(text):
    return len(text) <= 512 and not any(char in ENVELOPE_MARKS for char in text)


def decode_single_object(text, repairs):
    try:
        result, end = DECODER.raw_decode(text)
    except RecursionError:
        raise JsonOutputProblem("too_deep") from None
    except ValueError as error:
        if isinstance(error, (json.JSONDecodeError, JsonOutputProblem)):
            raise
        raise JsonOutputProblem("invalid_number") from None
    remainder = text[end:].strip()
    if remainder:
        if (not is_plain_envelope(remainder) or remainder[0].isdigit()
                or remainder in ("true", "false", "null")):
            raise JsonOutputProblem("ambiguous_envelope")
        repairs.add("prose_wrapper")
    if not isinstance(result, dict):
        raise JsonOutputProblem("root_type")
    return result


def normalize_punctuation(text):
    output, repairs = [], set()
    quoted = escaped = False
    previous = None
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
                previous = len(output)
            elif ord(char) < 32:
                output.append(json.dumps(char)[1:-1])
                repairs.add("literal_control")
                continue
            output.append(char)
            continue
        if char == '"':
            quoted = True
        normalized = char.translate(STRUCTURAL_MARKS)
        if normalized != char:
            repairs.add("structural_punctuation")
        if previous is not None:
            last = output[previous]
            if normalized in "]}" and last == ",":
                output[previous] = " "
                repairs.add("trailing_comma")
            elif normalized in "[{" and last in "]}":
                output.append(",")
                repairs.add("container_separator")
        if not normalized.isspace():
            previous = len(output)
        output.append(normalized)
    return "".join(output), repairs


def decode_vision_json(content):
    repairs = set()
    if isinstance(content, dict):
        return content, {"object_content"}
    if isinstance(content, list) and content and all(
            isinstance(block, dict) and block.get("type") in ("text", "output_text")
            and isinstance(block.get("text"), str) for block in content):
        content = "".join(block["text"] for block in content)
        repairs.add("text_content_blocks")
    if not isinstance(content, str):
        raise JsonOutputProblem("empty" if content is None else "content_type")
    if len(content) > MAX_CONTENT_CHARS:
        raise JsonOutputProblem("size")
    text = content.strip()
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff").lstrip()
        repairs.add("bom")
    if not text:
        raise JsonOutputProblem("empty")
    fence = FENCE.fullmatch(text)
    if fence and is_plain_envelope(fence[1]) and is_plain_envelope(fence[3]):
        text = fence[2].strip()
        repairs.add("markdown_fence")
    elif text[0] not in '{"[｛［':
        start = next((i for i, char in enumerate(text[:513]) if char in "{｛"), None)
        if start and is_plain_envelope(text[:start]):
            text = text[start:]
            repairs.add("prose_wrapper")
    try:
        return decode_single_object(text, repairs), repairs
    except json.JSONDecodeError as error:
        normalized, changes = normalize_punctuation(text)
        if changes:
            try:
                result = decode_single_object(normalized, repairs)
            except json.JSONDecodeError:
                pass
            else:
                return result, repairs | changes
        raise JsonOutputProblem("syntax", line=error.lineno, column=error.colno) from None
