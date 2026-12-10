from trustlayer.policy import clean_field, injected, redact
from trustlayer.providers import Completion, NO_CONTEXT, ticket_requested

REFUSAL = "This request was blocked by the input security policy."


def chat(store, provider, role, question):
    if injected(question):
        return {"state": "blocked", "answer": REFUSAL, "sources": [], "signals": ["input_injection"]}, None

    signals = []
    safe_question = redact(question)
    if safe_question != question:
        signals.append("input_redacted")

    context = []
    for source in store.search(role, safe_question):
        if injected(source["title"]) or injected(source["text"]):
            signals.append("source_quarantined")
            continue
        title, body = redact(source["title"]), redact(source["text"])
        if title != source["title"] or body != source["text"]:
            signals.append("source_redacted")
        context.append({"id": source["id"], "title": title, "text": body})

    if context or ticket_requested(safe_question):
        completion = provider.complete(safe_question, context)
    else:
        completion = Completion(answer=NO_CONTEXT)
    answer = redact(completion.answer)
    if answer != completion.answer:
        signals.append("output_redacted")
    blocked = injected(completion.answer)
    if blocked:
        answer = "The output was blocked by the security policy."
        signals.append("output_injection")
    proposal = completion.ticket_title
    if proposal and (not clean_field(proposal) or blocked or not proposal.strip()):
        proposal = None
        signals.append("tool_proposal_blocked")
    citations = {source["id"]: {"id": source["id"], "title": source["title"]} for source in context}
    return {"state": "blocked" if blocked else "answered", "answer": answer, "sources": list(citations.values()),
            "signals": list(dict.fromkeys(signals))}, proposal
