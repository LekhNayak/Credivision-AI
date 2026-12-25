"""Builds the adapters that the settings ask for. Tests replace single fields."""

from dataclasses import dataclass
from functools import cache

from app.core.config import Settings, get_settings
from app.core.interfaces import (
    AccountAggregatorProvider,
    BureauProvider,
    DigiLockerProvider,
    DocumentReader,
    FaceProvider,
    IpCountryProvider,
    LedgerClient,
    LivenessProvider,
    LLMProvider,
    PanProvider,
    StorageProvider,
)
from app.core.redis import redis_client
from app.interview.llm import GroqExtractor
from app.ledger.client import HttpLedger
from app.providers import fakes, mocks
from app.providers.reader import GroqDocumentReader
from app.providers.storage import LocalStorage, S3Storage
from app.providers.video import FakeVideo, LiveKitVideo, VideoProvider
from app.providers.vision import InsightFaceMatcher, MiniFasNetLiveness


@dataclass
class Providers:
    llm: LLMProvider
    storage: StorageProvider
    video: VideoProvider
    face: FaceProvider
    liveness: LivenessProvider
    documents: DocumentReader
    pan: PanProvider
    digilocker: DigiLockerProvider
    bureau: BureauProvider
    account_aggregator: AccountAggregatorProvider
    ip_country: IpCountryProvider
    ledger: LedgerClient


def _llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "fake":
        return fakes.FakeLLM()
    if settings.groq_api_key is None:
        raise ValueError("LLM_PROVIDER=groq needs GROQ_API_KEY in .env. Or set LLM_PROVIDER=fake")
    return GroqExtractor(settings.groq_api_key.get_secret_value(), settings.groq_model)


def _face(settings: Settings) -> FaceProvider:
    if settings.face_backend == "fake":
        return fakes.FakeFace()
    return InsightFaceMatcher()


def _liveness(settings: Settings) -> LivenessProvider:
    if settings.liveness_backend == "fake":
        return fakes.FakeLiveness()
    return MiniFasNetLiveness()


def _documents(settings: Settings) -> DocumentReader:
    if settings.llm_provider == "fake":
        return fakes.FakeDocumentReader()
    if settings.groq_api_key is None:
        raise ValueError("LLM_PROVIDER=groq needs GROQ_API_KEY")
    return GroqDocumentReader(settings.groq_api_key.get_secret_value())


def _ledger(settings: Settings) -> LedgerClient:
    if settings.ledger_backend == "fake":
        return fakes.FakeLedger(redis_client())
    if not settings.ledger_service_url or not settings.ledger_service_token:
        raise ValueError("LEDGER_BACKEND=fabric needs LEDGER_SERVICE_URL and LEDGER_SERVICE_TOKEN")
    return HttpLedger(settings.ledger_service_url, settings.ledger_service_token.get_secret_value())


def build(settings: Settings) -> Providers:
    storage: StorageProvider = (
        S3Storage(settings)
        if settings.storage_backend == "s3"
        else LocalStorage(settings.storage_local_path)
    )
    return Providers(
        llm=_llm(settings),
        storage=storage,
        video=LiveKitVideo(settings) if settings.livekit_url else FakeVideo(storage),
        face=_face(settings),
        liveness=_liveness(settings),
        documents=_documents(settings),
        pan=mocks.MockPan(),
        digilocker=mocks.MockDigiLocker(),
        bureau=mocks.MockBureau(),
        account_aggregator=mocks.MockAccountAggregator(),
        ip_country=fakes.FakeIpCountry(),
        ledger=_ledger(settings),
    )


@cache
def get_providers() -> Providers:
    return build(get_settings())
