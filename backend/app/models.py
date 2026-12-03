from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.config import settings
from app.services.seafile_store import DEFAULT_FOLDER, DEFAULT_FORMATS


class ErrorResponse(BaseModel):
    error: str
    detail: str


class UserInfo(BaseModel):
    id: str
    email: str | None = None
    is_admin: bool = False


class FileInfo(BaseModel):
    id: str
    original_filename: str
    media_type: str
    file_size: int
    has_video: bool = False


class TranscriptionSettings(BaseModel):
    file_id: str
    language: str | None = None
    model: str | None = None
    min_speakers: int = 0
    max_speakers: int = 0
    initial_prompt: str | None = None
    hotwords: str | None = None

    # The ASR backends take "auto" as Auto-detect; stored, it is NULL like a
    # missing language, so `transcriptions.language` has one value for it.
    @field_validator("language")
    @classmethod
    def _auto_is_no_language(cls, v: str | None) -> str | None:
        return None if v == "auto" else v

    @model_validator(mode="after")
    def _check_speaker_bounds(self) -> "TranscriptionSettings":
        if self.min_speakers < 0 or self.max_speakers < 0:
            raise ValueError("min_speakers and max_speakers must be 0 or greater")
        if self.min_speakers > 0 and self.max_speakers > 0 and self.max_speakers < self.min_speakers:
            raise ValueError("max_speakers must not be lower than min_speakers")
        return self


class PromptBudgetRequest(BaseModel):
    initial_prompt: str | None = None
    hotwords: str | None = None


class PromptBudget(BaseModel):
    tokens: int
    limit: int


class TranscriptionStatus(BaseModel):
    id: str
    status: str
    progress: float | None = None
    error: str | None = None
    # Stable reason for a failure, next to the English `error` that API clients may
    # rely on: server_restarted, timeout, asr_unreachable, asr_failed or unknown.
    error_code: str | None = None


class Utterance(BaseModel):
    start: int
    end: int
    text: str
    speaker: str | None = None


class TranscriptionResult(BaseModel):
    id: str
    status: str
    utterances: list[Utterance] = []
    text: str = ""
    language: str | None = None


class TranscriptionUpdateRequest(BaseModel):
    utterances: list[Utterance]


class TranscriptionListItem(BaseModel):
    id: str
    file_id: str
    original_filename: str
    status: str
    language: str | None = None
    model: str | None = None
    created_at: str
    file_size: int = 0
    expires_at: str
    archived: bool = False
    title: str | None = None
    has_video: bool = False


class SpeakerMappingRequest(BaseModel):
    mappings: dict[str, str]  # {"Speaker 1": "Dr. Mueller"}


class RenameRequest(BaseModel):
    filename: str


class TitleRequest(BaseModel):
    title: str


class ChapterHint(BaseModel):
    title: str | None = None
    description: str | None = None

    @model_validator(mode="after")
    def at_least_one_field(self) -> "ChapterHint":
        if not self.title and not self.description:
            raise ValueError("At least one of title or description must be provided")
        return self


class SummarizeRequest(BaseModel):
    chapter_hints: list[ChapterHint] | None = None
    language: str | None = None

    @field_validator("chapter_hints")
    @classmethod
    def max_hints(cls, v: list[ChapterHint] | None) -> list[ChapterHint] | None:
        if v and len(v) > 30:
            raise ValueError("Maximum 30 chapter hints allowed")
        return v


class SummaryChapter(BaseModel):
    title: str
    start_time: int
    end_time: int
    summary: str


class SummaryResult(BaseModel):
    summary: str
    chapters: list[SummaryChapter]
    chapter_hints: list[ChapterHint] | None = None
    language: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None


class ProtocolRequest(BaseModel):
    language: str | None = None


class ProtocolKeyPoint(BaseModel):
    topic: str
    speaker: str
    timestamp: int | None  # milliseconds, null if not determinable
    content: str


class ProtocolDecision(BaseModel):
    decision: str
    timestamp: int | None  # milliseconds, null if not determinable


class ProtocolActionItem(BaseModel):
    task: str
    assignee: str
    timestamp: int | None  # milliseconds, null if not determinable


class ProtocolResult(BaseModel):
    title: str
    participants: list[str]
    key_points: list[ProtocolKeyPoint]
    decisions: list[ProtocolDecision]
    action_items: list[ProtocolActionItem]
    language: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None


class RefineRequest(BaseModel):
    context: str | None = None


class LLMRefinementResponse(BaseModel):
    """Raw response from LLM provider — no provider/model metadata."""

    utterances: list[Utterance]
    changes_summary: str
    # Half-open, 0-based utterance index ranges whose chunk failed every
    # retry. Those utterances are the input text, unrefined.
    failed_ranges: list[tuple[int, int]] = []


class RefinementMetadata(BaseModel):
    """Assembled by the router after the LLM call."""

    changed_indices: list[int]
    changes_summary: str
    context: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    created_at: str | None = None
    # Half-open, 0-based ranges still holding original text because their
    # chunk failed. Empty for complete refinements and for rows written before
    # this field existed. POST /api/refine/{id}/retry re-runs exactly these.
    failed_ranges: list[tuple[int, int]] = []
    # sha256 of the original utterance texts when this refinement was made
    # (source_tracking.hash_utterance_texts). Lets a read report `stale` when
    # the original was edited afterwards, the way translation does. None on
    # rows written before this field existed — those never report stale.
    source_hash: str | None = None


class RefinementResult(BaseModel):
    """Full response returned to the frontend."""

    utterances: list[Utterance]
    metadata: RefinementMetadata
    # True when the original's texts no longer match metadata.source_hash:
    # this refinement was made from an older original.
    stale: bool = False


class AnalysisListItem(BaseModel):
    id: str
    template: str | None = None
    language: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    created_at: str | None = None
    source: Literal["original", "refined"] | None = None


class AnalysisRequest(BaseModel):
    template: str | None = "summary"
    custom_prompt: str | None = None
    language: str | None = None
    chapter_hints: list[ChapterHint] | None = None
    agenda: str | None = None
    source: Literal["original", "refined"] | None = None


class TranslationRequest(BaseModel):
    target_language: str
    source: Literal["original", "refined"] | None = None
    # Translate again even when a translation for this language and source is
    # stored, so an out-of-date one can be replaced.
    force: bool = False


class TranslationResult(BaseModel):
    utterances: list[Utterance]
    language: str
    source: Literal["original", "refined"]
    source_hash: str | None = None
    stale: bool = False
    source_available: bool = True


class ConfigResponse(BaseModel):
    asr_backend: str
    whisper_models: list[str]
    default_model: str
    llm_available: bool
    logout_url: str
    popular_languages: list[str] = []
    enabled_languages: list[str] = []
    api_tokens_enabled: bool = False
    api_token_default_expiry_days: int = 90
    contact_email: str = ""
    is_admin: bool = False
    invitation_mode: bool = False
    default_expiry_hours: int = 72
    archive_expiry_hours: int = 4320
    privacy_notice: bool = False
    support_assistant_enabled: bool = False
    seafile_enabled: bool = False
    seafile_name: str = ""


# --- Invitations ---


class InvitationCreate(BaseModel):
    email: str


class InvitationListItem(BaseModel):
    id: str
    email: str
    status: str
    created_at: str
    expires_at: str
    created_by: str
    accepted_at: str | None = None


class InvitationCreated(InvitationListItem):
    token: str  # raw token, returned only on creation


class InvitationAcceptRequest(BaseModel):
    token: str


class InvitationAcceptResponse(BaseModel):
    redirect_url: str  # Keycloak account-setup URL


# --- Presets ---


class TranscriptionPresetCreate(BaseModel):
    name: str
    language: str | None = None
    model: str | None = None
    min_speakers: int = 0
    max_speakers: int = 0
    initial_prompt: str | None = None
    hotwords: str | None = None


class TranscriptionPresetResponse(TranscriptionPresetCreate):
    id: str
    model: str
    created_at: str | None = None
    updated_at: str | None = None


class AnalysisPresetCreate(BaseModel):
    name: str
    template: str | None = None
    custom_prompt: str | None = None
    language: str | None = None
    chapter_hints: list[ChapterHint] | None = None
    agenda: str | None = None


class AnalysisPresetResponse(AnalysisPresetCreate):
    id: str
    created_at: str | None = None
    updated_at: str | None = None


class RefinementPresetCreate(BaseModel):
    name: str
    context: str | None = None


class RefinementPresetResponse(RefinementPresetCreate):
    id: str
    created_at: str | None = None
    updated_at: str | None = None


class BundleCreate(BaseModel):
    name: str
    transcription_preset_id: str | None = None
    analysis_preset_id: str | None = None
    refinement_preset_id: str | None = None
    translate_language: str | None = None


class BundleResponse(BundleCreate):
    id: str
    is_default: bool = False
    created_at: str | None = None
    updated_at: str | None = None


class BundleExpandedResponse(BundleResponse):
    transcription_preset: TranscriptionPresetResponse | None = None
    analysis_preset: AnalysisPresetResponse | None = None
    refinement_preset: RefinementPresetResponse | None = None


# --- API Tokens ---


class TokenCreateRequest(BaseModel):
    name: str
    expires_in_days: int = Field(default_factory=lambda: settings.API_TOKEN_DEFAULT_EXPIRY_DAYS, ge=1, le=365)

    @field_validator("name")
    @classmethod
    def name_length(cls, v: str) -> str:
        stripped = v.strip()
        if not (1 <= len(stripped) <= 64):
            raise ValueError("Name must be 1–64 characters")
        return stripped


class TokenCreateResponse(BaseModel):
    id: str
    name: str
    prefix: str
    created_at: str
    expires_at: str | None = None
    token: str  # raw token — only present in creation response


class TokenListItem(BaseModel):
    id: str
    name: str
    prefix: str
    created_at: str
    expires_at: str | None = None
    last_used_at: str | None = None
    revoked_at: str | None = None
    expiry_warning: Literal["soon", "expired"] | None = None


class SeafileConnectionRequest(BaseModel):
    token: str | None = None
    folder: str = DEFAULT_FOLDER
    formats: list[Literal["txt", "srt", "vtt", "json"]] = Field(
        default_factory=lambda: list(DEFAULT_FORMATS), min_length=1
    )
    include_audio: bool = True
    auto_save: bool = True

    @field_validator("formats")
    @classmethod
    def _dedupe_formats(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class SeafileConnectionResponse(BaseModel):
    connected: bool
    repo_name: str | None = None
    folder: str | None = None
    formats: list[str] = []
    include_audio: bool = True
    auto_save: bool = True
    error_code: str | None = None
    folder_url: str | None = None


class SeafileTextFile(BaseModel):
    name: str
    content: str


class SeafileSaveRequest(BaseModel):
    files: list[SeafileTextFile] = []


class SeafileExportResponse(BaseModel):
    status: Literal["none", "saving", "saved", "failed"]
    saved_at: str | None = None
    error_code: str | None = None
    folder_url: str | None = None
