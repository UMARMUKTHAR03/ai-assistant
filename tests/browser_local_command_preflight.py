"""Shared assertions for actual typed, bounded local command browser journeys.

Use the real composer, not a mocked classifier. The caller submits the returned
draft and retains its existing artifact/receipt, scope and no-egress checks.
"""
from playwright.sync_api import expect


def not_local(page, field, send, message, recipient):
    field.fill(message)
    assert field.input_value() == message
    expect(send).not_to_have_attribute("aria-describedby", recipient)
    if not page.evaluate("()=>chatReady"):
        expect(send).to_be_disabled()


def prepare_local(page, field, send, command, recipient):
    def eligible(text):
        field.fill(text)
        assert field.input_value() == text
        expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby", recipient)

    # Existing exact plain grammar stays eligible.
    eligible(command)
    # Raw interior control and actual logical excess stay ineligible even
    # though surrounding whitespace alone is allowed.
    not_local(page, field, send, command[:1] + "\n" + command[1:], recipient)
    not_local(page, field, send, command + " x" * 200, recipient)
    # Outer-only padding can exceed the command bound; the exact bounded
    # logical command is still the same. No draft canonicalization/mutation.
    eligible("\n" + " " * 200 + command + " " * 200 + "\n")
    wrapped = "\n " + command + " \n"
    eligible(wrapped)
    return wrapped
