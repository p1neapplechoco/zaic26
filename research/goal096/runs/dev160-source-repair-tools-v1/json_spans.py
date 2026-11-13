"""Select JSON spans without decoding skipped values (saved answers stay opaque)."""
import json


def end(text, start):
    i = start
    while text[i].isspace():
        i += 1
    if text[i] == '"':
        i += 1
        while True:
            if text[i] == '\\':
                i += 2
            elif text[i] == '"':
                return i + 1
            else:
                i += 1
    if text[i] in '[{':
        stack = [text[i]]
        i += 1
        while stack:
            if text[i] == '"':
                i = end(text, i)
            elif text[i] in '[{':
                stack.append(text[i])
                i += 1
            elif text[i] in ']}':
                assert (stack.pop(), text[i]) in {('[', ']'), ('{', '}')}
                i += 1
            else:
                i += 1
        return i
    while i < len(text) and text[i] not in ',]}\r\n':
        i += 1
    return i


def members(text):
    i = 1
    while True:
        while text[i].isspace() or text[i] == ',':
            i += 1
        if text[i] == '}':
            return
        stop = end(text, i)
        key = json.loads(text[i:stop])
        i = stop
        while text[i].isspace() or text[i] == ':':
            i += 1
        stop = end(text, i)
        yield key, text[i:stop]
        i = stop


def elements(text):
    i = 1
    while True:
        while text[i].isspace() or text[i] == ',':
            i += 1
        if text[i] == ']':
            return
        stop = end(text, i)
        yield text[i:stop]
        i = stop


def select(text, key):
    return next((value for name, value in members(text) if name == key), None)


def value(text, key):
    selected = select(text, key)
    return json.loads(selected) if selected is not None else None
