"""Creative Director revision wording (project D5 rules 1 and 4, amended 2026-12-04).

m2-copywriter design D5: copy revisions keep caption numbers and order; a title
changes only when the Critic asks; a retitled caption gets a new image in the
same round. The Director's prompt must ask for exactly that, or the Copywriter's
retitle path never fires. The source is read as text (no ADK import needed).
"""

from __future__ import annotations

from pathlib import Path

PROMPT = Path(__file__).resolve().parent.parent / "agents" / "creative_director" / "prompt.py"


def test_copy_revision_keeps_numbers_and_allows_requested_retitle() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "Keep the same three caption titles" not in text
    assert "Keep the caption numbers and their order" in text
    assert "Keep each caption's title unless the critic asks for a different" in text


def test_retitled_caption_gets_a_designer_call_in_the_same_round() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "A copy revision changed a caption's title → also call the **designer** in the same round" in text
    assert "RETITLED CAPTIONS:" in text


# m3-designer design D13: what the Director sends the Designer and how it handles failed images.


def test_designer_receives_key_strategic_insights() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "Call designer tool with: original brief + posts from STEP 2 + the **Key Strategic Insights**" in text


def test_failed_images_do_not_stop_the_run() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "**VERIFY** tool_output contains image concepts and `gcs_uri` values (not error)" not in text
    assert "at least one `gs://` URI on a `Generated:` line" in text
    assert "**IF NO IMAGE AT ALL**" in text
    assert "then CONTINUE with the images that exist" in text


def test_concept_name_line_is_used_and_critic_told_about_missing_images() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "with the `Concept name:`\n       value" in text
    assert "the concept name from its `Concept name:` line" in text
    assert "Captions without an image:" in text


# m4-critic design D15: the critic's full review and re-review carry the same contents.


def test_critic_review_carries_brief_insights_captions_and_full_blocks() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "strategy + copy + designer output" not in text
    assert "Call critic tool with: original brief + the **Key Strategic Insights** section from STEP 1" in text
    assert "the designer's FULL blocks from STEP 3" in text
    assert "including each `Prompt:`, `Generated:`, and `Format:` line" in text


def test_re_review_has_the_same_contents_and_label() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "with the same contents as STEP 4: the original brief, the Key Strategic Insights section" in text
    assert "the latest designer blocks (the gcs_uri of every current image, revised or not)" in text
    assert "The critic has no memory of the first review" in text
    assert 'Label the request "RE-REVIEW (after revision round N of 2)"' in text


# m5-project-manager design D16: STEP 5's request shape, K22, and the retry offers.


def test_step5_sends_the_d2_request_shape_with_one_example() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    step5 = text[text.index("**STEP 5 - Execute Project Planning:**"):text.index("**FINAL - Present Complete Campaign:**")]
    labels = ["CAMPAIGN BRIEF:", "INSTAGRAM CAPTIONS:", "VISUAL CONCEPTS:", "REVIEW:",
              "Generated Images (links expire 24 h after the run):"]
    positions = [step5.index(label) for label in labels]
    assert positions == sorted(positions)
    assert "- Caption 1 - caption-1-readiness-ecosystem - 1:1 square" in step5
    assert "- caption-1-readiness-ecosystem: https://" in step5 and " - gs://<bucket>/campaign-images/" in step5
    assert "Pair each get_image_links entry with the gs:// URI and the Format: line" in step5
    assert "the OVERALL ASSESSMENT block of the LAST critic verdict" in step5


def test_pm_failure_continues_to_final() -> None:
    """K22: a PM failure is reported, FINAL still runs, and the timeline section says why."""
    text = PROMPT.read_text(encoding="utf-8")
    step5 = text[text.index("**STEP 5 - Execute Project Planning:**"):text.index("**FINAL - Present Complete Campaign:**")]
    assert "**IF ERROR:** Report and STOP" not in step5
    assert "the Project Manager step is non-fatal" in step5
    assert "continue to FINAL with every other section" in step5
    assert '"Project Timeline: not available — <error>"' in step5
    assert "(except the Project Manager step (non-fatal): see STEP 5)" in text
    assert "except the Project Manager step (non-fatal)" in text.split("**Remember - Quick Reference:**")[1]
    assert "due to API rate limits" not in text


def test_notion_failure_offers_sync_first_then_replan() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    sync, replan = text.index('"Sync this plan to Notion"'), text.index('"Re-plan from scratch"')
    assert sync < replan
    assert '"EXISTING PLAN:"' in text and "followed by the plan exactly as shown" in text
    assert "call `get_image_links` again if the links may have" in text


def test_template_still_formats() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("director_prompt", PROMPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert "{" not in module.SYSTEM_INSTRUCTION_TEMPLATE.format(available_agents="x")


# m6-director design D4: the link lifetime comes from get_image_links, never a fixed hour.


def _step5_and_final(text: str) -> tuple[str, str]:
    step5 = text[text.index("**STEP 5 - Execute Project Planning:**"):text.index("**FINAL - Present Complete Campaign:**")]
    final = text[text.index("**FINAL - Present Complete Campaign:**"):text.index("6. **Communication with User**")]
    return step5, final


def test_generated_images_header_takes_the_returned_lifetime() -> None:
    step5, final = _step5_and_final(PROMPT.read_text(encoding="utf-8"))
    for section in (step5, final):
        assert '"Generated Images (links expire <expires_in_hours> h after the run):"' in section.replace("\n         ", " ")
        assert '"Generated Images (links are not signed):"' in section
    assert "`expires_in_hours` number" in step5
    assert '"signed": false' in step5


def test_retry_rule_refers_to_the_returned_lifetime() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "call `get_image_links` again if the links may have\n       expired (see the lifetime `get_image_links` returned: `expires_in_hours`)" in text
    assert "more than an hour" not in text


def test_no_fixed_one_hour_lifetime_left() -> None:
    text = PROMPT.read_text(encoding="utf-8").lower()
    assert "one hour" not in text and "1 h " not in text and "after one hour" not in text


# m6-director task 8.2: found in the placeholder flow run, the Director summarized the posts it
# passed to the critic (first review 2/10: "a summary rather than full captions") and to the
# copywriter's revision, and shortened the PM's plan in FINAL.


def test_work_is_passed_on_verbatim() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "**Pass work on VERBATIM.**" in text
    assert "Never summarize,\n   shorten, renumber, or reformat it" in text
    assert "the 3 posts from STEP 2 VERBATIM (every line, as the copywriter wrote\n       them, never a summary)" in text
    assert "INSTAGRAM CAPTIONS: [the 3 posts, verbatim]" in text
    assert "[Include the latest 3 posts VERBATIM: every line, headings, hashtags, and CTA]" in text
    assert "[Include the latest 3 posts verbatim, so the visuals match the final copy]" in text
    assert "the latest 3 posts VERBATIM, the latest designer blocks" in text


def test_final_shows_the_full_plan() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    final = text[text.index("**FINAL - Present Complete Campaign:**"):text.index("6. **Communication with User**")]
    assert "the project_manager's FULL plan VERBATIM" in final
    assert "Task List table, the Budget, the Milestones, and the Notion Status line" in final
    assert "never shortened" in final


def test_gcs_uris_are_copied_exactly() -> None:
    """m6-director task 8.3: the Director dropped `campaign-images/` from one URI it passed to
    get_image_links, so that link (and the PM's Notion bullet) pointed at a missing object."""
    text = PROMPT.read_text(encoding="utf-8")
    assert "Copy\n       each `gs://` URI character for character from its `Generated:` line" in text
    assert "never retype, shorten, or rebuild it" in text
    assert "each copied\n       exactly from its `Generated:` line." in text


def test_never_presents_rewritten_work_as_delivered() -> None:
    """Task 8.4: after compaction the Director had captions rewritten and called them "as delivered"."""
    text = PROMPT.read_text(encoding="utf-8")
    assert "**Never pass off rewritten work as delivered.**" in text
    assert "Never present new or rewritten work as the version that was\n   delivered." in text


def test_failed_image_review_is_retried_not_regenerated() -> None:
    # m6-director D12: a transient 403 in the Critic's image review once forced 3 paid regenerations.
    text = PROMPT.read_text(encoding="utf-8")
    assert "**Failed image reviews - retry the review, never regenerate:**" in text
    assert 'REVIEW RETRY (not a revision round)' in text
    assert "**Never** call the designer for a caption whose only issue is \"review failed\"" in text
    assert "Never call that image approved." in text
