from enum import Enum
from dataclasses import dataclass
from typing import Optional


class StageType(str, Enum):
    AUTO = "auto"
    HUMAN = "human"


class WorkflowStage(str, Enum):
    INGEST = "ingest"
    TRANSCRIBE = "transcribe"
    REVIEW_TRANSCRIPTION = "review_transcription"
    DETECT_FACES = "detect_faces"
    RECOMMEND_CLIPS = "recommend_clips"
    REVIEW_CLIPS = "review_clips"
    GENERATE_HOOKS = "generate_hooks"
    GENERATE_CAPTIONS = "generate_captions"
    REVIEW_CONTENT = "review_content"
    RENDER_VARIANTS = "render_variants"
    REVIEW_OUTPUT = "review_output"
    EXPORT = "export"
    COMPLETE = "complete"


@dataclass
class StageDefinition:
    stage: WorkflowStage
    stage_type: StageType
    next_stage: Optional[WorkflowStage]
    description: str


STAGE_PIPELINE = [
    StageDefinition(WorkflowStage.INGEST, StageType.AUTO, WorkflowStage.TRANSCRIBE, "Extract metadata and organize files"),
    StageDefinition(WorkflowStage.TRANSCRIBE, StageType.AUTO, WorkflowStage.REVIEW_TRANSCRIPTION, "AI transcription and SRT generation"),
    StageDefinition(WorkflowStage.REVIEW_TRANSCRIPTION, StageType.HUMAN, WorkflowStage.DETECT_FACES, "Verify and edit transcript"),
    StageDefinition(WorkflowStage.DETECT_FACES, StageType.AUTO, WorkflowStage.RECOMMEND_CLIPS, "Detect face coordinates in frames"),
    StageDefinition(WorkflowStage.RECOMMEND_CLIPS, StageType.AUTO, WorkflowStage.REVIEW_CLIPS, "AI identifies clip segments"),
    StageDefinition(WorkflowStage.REVIEW_CLIPS, StageType.HUMAN, WorkflowStage.GENERATE_HOOKS, "Select or reject clip recommendations"),
    StageDefinition(WorkflowStage.GENERATE_HOOKS, StageType.AUTO, WorkflowStage.GENERATE_CAPTIONS, "AI generates hooks for each clip"),
    StageDefinition(WorkflowStage.GENERATE_CAPTIONS, StageType.AUTO, WorkflowStage.REVIEW_CONTENT, "AI generates caption text"),
    StageDefinition(WorkflowStage.REVIEW_CONTENT, StageType.HUMAN, WorkflowStage.RENDER_VARIANTS, "Approve or edit hooks and captions"),
    StageDefinition(WorkflowStage.RENDER_VARIANTS, StageType.AUTO, WorkflowStage.REVIEW_OUTPUT, "Create all crop variants"),
    StageDefinition(WorkflowStage.REVIEW_OUTPUT, StageType.HUMAN, WorkflowStage.EXPORT, "Final review before export"),
    StageDefinition(WorkflowStage.EXPORT, StageType.AUTO, WorkflowStage.COMPLETE, "Generate FCPXML and final files"),
    StageDefinition(WorkflowStage.COMPLETE, StageType.AUTO, None, "Workflow finished"),
]

HUMAN_REVIEW_STAGES = {
    WorkflowStage.REVIEW_TRANSCRIPTION,
    WorkflowStage.REVIEW_CLIPS,
    WorkflowStage.REVIEW_CONTENT,
    WorkflowStage.REVIEW_OUTPUT,
}

# Lookup helpers
STAGE_MAP = {s.stage: s for s in STAGE_PIPELINE}


def get_stage_definition(stage: WorkflowStage) -> StageDefinition:
    return STAGE_MAP[stage]


def get_next_stage(stage: WorkflowStage) -> Optional[WorkflowStage]:
    return STAGE_MAP[stage].next_stage


def is_human_stage(stage: WorkflowStage) -> bool:
    return STAGE_MAP[stage].stage_type == StageType.HUMAN


def get_stage_index(stage: WorkflowStage) -> int:
    """Zero-based index of stage in STAGE_PIPELINE."""
    for i, s in enumerate(STAGE_PIPELINE):
        if s.stage == stage:
            return i
    raise ValueError(f"Unknown stage: {stage}")


def get_stages_between(start: WorkflowStage, end: WorkflowStage) -> list:
    """Ordered list of stages strictly between start and end (exclusive)."""
    start_idx = get_stage_index(start)
    end_idx = get_stage_index(end)
    return [s.stage for s in STAGE_PIPELINE[start_idx + 1:end_idx]]


def get_auto_stages_between(start: WorkflowStage, end: WorkflowStage) -> list:
    """Only the AUTO stages between start and end."""
    return [
        s for s in get_stages_between(start, end)
        if STAGE_MAP[s].stage_type == StageType.AUTO
    ]