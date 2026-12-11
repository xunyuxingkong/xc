"""Answer-safe projections shared by the index, the client and the training services.

The index stores complete records. Everything that leaves the repository for
display must pass through one of these projections so that answers, grading
rules, explanations and per-paper answer mappings never reach a preview.
"""

HIDDEN_QUESTION_FIELDS = frozenset({"correct_answer", "solutions", "grading", "pitfalls", "explanation_status"})
HIDDEN_OCCURRENCE_FIELDS = frozenset({"answer_in_paper", "option_key_map"})
GRADABLE_ANSWER_STATUS = "provided"


def public_question(question):
    """A question without its answer, grading rule or explanation."""
    return {key: value for key, value in question.items() if key not in HIDDEN_QUESTION_FIELDS}


def public_occurrence(occurrence):
    """A paper slot without the answer printed in that paper or its option mapping."""
    return {key: value for key, value in occurrence.items() if key not in HIDDEN_OCCURRENCE_FIELDS}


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
    """Analysis metadata with the layer names but without any solution text."""
    outline = {key: value for key, value in analysis.items() if key != "layers"}
    outline["layers"] = sorted(analysis.get("layers", {}))
    return outline


def is_gradable(question):
    """Only questions whose answer is settled may be scored automatically."""
    return question.get("answer_status", GRADABLE_ANSWER_STATUS) == GRADABLE_ANSWER_STATUS
