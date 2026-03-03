import pytest

from backend.services.workflow.stages import (
    STAGE_PIPELINE,
    StageType,
    WorkflowStage,
    get_next_stage,
    get_stage_definition,
    is_human_stage,
)

# Expected pipeline order
EXPECTED_ORDER = [
    WorkflowStage.INGEST,
    WorkflowStage.TRANSCRIBE,
    WorkflowStage.REVIEW_TRANSCRIPTION,
    WorkflowStage.DETECT_FACES,
    WorkflowStage.RECOMMEND_CLIPS,
    WorkflowStage.REVIEW_CLIPS,
    WorkflowStage.GENERATE_HOOKS,
    WorkflowStage.GENERATE_CAPTIONS,
    WorkflowStage.REVIEW_CONTENT,
    WorkflowStage.RENDER_VARIANTS,
    WorkflowStage.REVIEW_OUTPUT,
    WorkflowStage.EXPORT,
    WorkflowStage.COMPLETE,
]

HUMAN_STAGES = {
    WorkflowStage.REVIEW_TRANSCRIPTION,
    WorkflowStage.REVIEW_CLIPS,
    WorkflowStage.REVIEW_CONTENT,
    WorkflowStage.REVIEW_OUTPUT,
}


class TestStagePipeline:
    def test_pipeline_has_13_stages(self):
        assert len(STAGE_PIPELINE) == 13

    def test_pipeline_order_matches_expected(self):
        actual = [s.stage for s in STAGE_PIPELINE]
        assert actual == EXPECTED_ORDER

    def test_four_human_stages(self):
        human = [s for s in STAGE_PIPELINE if s.stage_type == StageType.HUMAN]
        assert len(human) == 4
        assert {s.stage for s in human} == HUMAN_STAGES

    def test_nine_auto_stages(self):
        auto = [s for s in STAGE_PIPELINE if s.stage_type == StageType.AUTO]
        assert len(auto) == 9

    def test_last_stage_is_complete_with_no_next(self):
        last = STAGE_PIPELINE[-1]
        assert last.stage == WorkflowStage.COMPLETE
        assert last.next_stage is None

    def test_all_non_terminal_stages_have_next(self):
        for stage_def in STAGE_PIPELINE[:-1]:
            assert stage_def.next_stage is not None, (
                f"{stage_def.stage.value} should have a next_stage"
            )

    def test_next_stage_chain_matches_pipeline_order(self):
        """Walking next_stage from INGEST should visit every stage in order."""
        visited = [STAGE_PIPELINE[0].stage]
        current = STAGE_PIPELINE[0].next_stage
        while current is not None:
            visited.append(current)
            current = get_next_stage(current)
        assert visited == EXPECTED_ORDER


class TestGetStageDefinition:
    def test_returns_correct_definition_for_each_stage(self):
        for stage_def in STAGE_PIPELINE:
            result = get_stage_definition(stage_def.stage)
            assert result.stage == stage_def.stage
            assert result.stage_type == stage_def.stage_type
            assert result.next_stage == stage_def.next_stage

    def test_ingest_is_auto(self):
        d = get_stage_definition(WorkflowStage.INGEST)
        assert d.stage_type == StageType.AUTO

    def test_review_transcription_is_human(self):
        d = get_stage_definition(WorkflowStage.REVIEW_TRANSCRIPTION)
        assert d.stage_type == StageType.HUMAN


class TestGetNextStage:
    def test_ingest_to_transcribe(self):
        assert get_next_stage(WorkflowStage.INGEST) == WorkflowStage.TRANSCRIBE

    def test_transcribe_to_review_transcription(self):
        assert get_next_stage(WorkflowStage.TRANSCRIBE) == WorkflowStage.REVIEW_TRANSCRIPTION

    def test_export_to_complete(self):
        assert get_next_stage(WorkflowStage.EXPORT) == WorkflowStage.COMPLETE

    def test_complete_returns_none(self):
        assert get_next_stage(WorkflowStage.COMPLETE) is None


class TestIsHumanStage:
    @pytest.mark.parametrize("stage", list(HUMAN_STAGES))
    def test_human_stages_return_true(self, stage):
        assert is_human_stage(stage) is True

    @pytest.mark.parametrize("stage", [
        WorkflowStage.INGEST,
        WorkflowStage.TRANSCRIBE,
        WorkflowStage.DETECT_FACES,
        WorkflowStage.RECOMMEND_CLIPS,
        WorkflowStage.GENERATE_HOOKS,
        WorkflowStage.GENERATE_CAPTIONS,
        WorkflowStage.RENDER_VARIANTS,
        WorkflowStage.EXPORT,
        WorkflowStage.COMPLETE,
    ])
    def test_auto_stages_return_false(self, stage):
        assert is_human_stage(stage) is False
