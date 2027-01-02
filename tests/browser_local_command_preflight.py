"""Shared assertions for actual typed, bounded local command browser journeys.

Use the real composer, not a mocked classifier. The caller submits the returned
draft and retains its existing artifact/receipt, scope and no-egress checks.
"""
from playwright.sync_api import expect


def not_local(page, field, send, message, recipient, *, private_hold=False):
    field.fill(message)
    assert field.input_value() == message
    expect(send).not_to_have_attribute("aria-describedby", recipient)
    if private_hold:
        expect(send).to_have_attribute("aria-describedby","private-file-refusal-description")
        expect(page.locator("#private-file-refusal-description")).to_be_visible()
        expect(send).to_be_enabled()
    elif not page.evaluate("()=>chatReady"):
        expect(send).to_be_disabled()


def prepare_local(page, field, send, command, recipient, *, overlong_refusal=False):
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
    not_local(page, field, send, command + " x" * 200, recipient, private_hold=overlong_refusal)
    # Outer-only padding can exceed the command bound; the exact bounded
    # logical command is still the same. No draft canonicalization/mutation.
    eligible("\n" + " " * 200 + command + " " * 200 + "\n")
    wrapped = "\n " + command + " \n"
    eligible(wrapped)
    return wrapped

def assert_reviewed_space_return(page, field, send, prefix, view_at_add):
    """Actual explicit saved Space Add: precisely the expected synchronous
    return to the same chat, exact reviewed-only marker, no new authority."""
    expect(page.locator(".chat")).to_be_visible()
    expect(page.locator("#space-view")).to_be_hidden()
    assert field.input_value().startswith(prefix)
    assert page.evaluate("""view=>{const m=privateReviewedDraft;return Boolean(m&&!m.initial&&m.text===input.value&&
        selectedFiles.length===0&&m.owner===window.account&&m.context===workspaceSessionContext&&
        m.thread===activeThreadId&&m.epoch===threadEpoch&&m.generation===assistantGeneration&&
        m.view===workspaceViewEpoch&&workspaceViewEpoch===view+1&&m.route==='chat'&&currentWorkspaceRoute()[0]==='chat');}""",view_at_add)
    expect(page.locator("#private-file-refusal-description")).to_be_hidden()
    if page.evaluate("()=>chatReady"):expect(send).to_be_enabled()
    else:expect(send).to_be_disabled()
