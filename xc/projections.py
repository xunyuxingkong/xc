"""Answer-safe projections shared by the index, the client and the training services.

The index stores complete records. Everything that leaves the repository for
display must pass through one of these projections, so that answers, grading
rules, explanations and per-paper answer mappings never reach a preview.

The projections are allow-lists: a field that is not named here is dropped even
if a future schema adds it. A deny-list would silently pass new fields through
the first time someone extends the schema.
"""

# Fields a reader may see while practising. Deliberately absent:
#   correct_answer, solutions, grading, pitfalls  -- the answer itself
#   explanation_status                            -- hints that an explanation exists
#   answer_dispute_reason                         -- free text that often quotes the answer
#   content_hash                                  -- internal cache key, no display value
PUBLIC_QUESTION_FIELDS = frozenset({
    "id", "schema_version", "module", "source", "stem", "options", "question_type",
    "primary_node_id", "related_node_ids", "method_ids", "difficulty",
    "target_time_seconds", "assets", "status", "revision", "group_id", "material_ids",
    "paper_refs", "source_ref", "answer_status", "node_links",
    # Runtime-only field written into attempt snapshots, not part of the schema.
    "materials",
})
PUBLIC_OCCURRENCE_FIELDS = frozenset({
    "schema_version", "id", "paper_id", "slot_key", "ordinal", "source_number",
    "number_basis", "original_number", "module", "module_basis", "question_id",
    "question_revision", "completeness", "reason", "material_ids", "group_id",
    "source_locator", "source_ref", "status", "revision",
})
PUBLIC_ANALYSIS_FIELDS = frozenset({
    "schema_version", "id", "question_id", "question_revision", "solution_key", "role",
    "origin", "status", "revision", "source_ref",
})
GRADABLE_ANSWER_STATUS = "provided"
ANSWER_STATUS_LABELS = {
    "provided": "答案已提供",
    "unknown": "答案待补",
    "disputed": "答案有争议",
    "ambiguous": "答案不唯一",
}


def _allowlisted(record, fields):
    return {key: value for key, value in record.items() if key in fields}


def question_family_key(question):
    """Grouping key for duplicates: B partition first, then same-content
    hash. Unknown family returns None -- a question id proves identity,
    never that its family is unseen (rectification step 2)."""
    family = question.get("family_id") or question.get("question_family_id")
    if family:
        return f"family:{family}"
    digest = question.get("content_hash")
    if digest:
        return f"hash:{digest}"
    return None


def proven_family_key(question):
    """Only an explicit B-partition family can prove unseen eligibility.
    A content hash proves duplication, not absence of near-duplicates."""
    family = question.get("family_id") or question.get("question_family_id")
    return f"family:{family}" if family else None


def public_question(question):
    """A question without its answer, grading rule or explanation."""
    return _allowlisted(question, PUBLIC_QUESTION_FIELDS)


def public_occurrence(occurrence):
    """A paper slot without the answer printed in that paper or its option mapping."""
    return _allowlisted(occurrence, PUBLIC_OCCURRENCE_FIELDS)


def public_paper_question(question, occurrence):
    """Apply source option labels without exposing the mapping or answer."""
    result = public_question(question)
    mapping = occurrence.get("option_key_map")
    if not mapping:
        return result
    options = {option["key"]: option for option in result.get("options", [])}
    remaining = set(options) - set(mapping.values())
    labels = dict(mapping)
    # Legacy records sometimes record only identity mappings for known keys.
    if all(source == canonical for source, canonical in mapping.items()):
        labels.update({key: key for key in remaining})
    result["options"] = [dict(options[canonical], key=source)
                         for source, canonical in sorted(labels.items()) if canonical in options]
    if len(result["options"]) != len(options):
        result["paper_options_incomplete"] = True
    return result


def analysis_outline(analysis):
    """Analysis metadata without solution layers, references or evidence."""
    outline = _allowlisted(analysis, PUBLIC_ANALYSIS_FIELDS)
    outline["layers"] = sorted(analysis.get("layers", {}))
    return outline


def answer_status_label(question):
    """Chinese label for a question that cannot be scored, or None when it can."""
    status = question.get("answer_status", GRADABLE_ANSWER_STATUS)
    if status == GRADABLE_ANSWER_STATUS:
        return None
    return ANSWER_STATUS_LABELS.get(status, f"答案状态 {status}")


def is_gradable(question):
    """Only questions whose answer is settled may be scored automatically."""
    return question.get("answer_status", GRADABLE_ANSWER_STATUS) == GRADABLE_ANSWER_STATUS
