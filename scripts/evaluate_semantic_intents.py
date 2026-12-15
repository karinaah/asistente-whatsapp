import argparse
import csv
import hashlib
import json
import statistics
import sys
import time

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))

import app.models.registry

from app.config.database import Base
from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMServiceError,
)
from app.models.assistant_chat import AssistantChatRequest
from app.models.semantic_intent import SemanticIntent
from app.models.user_db import UserDB
from app.repositories.conversation_message_repository import (
    ConversationMessageRepository,
)
from app.services.llm_factory import get_llm_service
from app.services.semantic_intent_service import (
    SemanticIntentService,
)
from app.services.semantic_intent_prompt_service import (
    SemanticIntentPromptService,
)


DATASET_PATH = (
    ROOT / "evaluations" / "semantic_intent_dataset.json"
)

RESULTS_DIR = ROOT / "evaluations" / "results"

LABELS = [intent.value for intent in SemanticIntent]

OPERATIONAL_INTENTS = {
    "task_query",
    "task_creation",
    "planning",
    "replanning",
    "active_task_delay",
    "remaining_minutes",
    "recommendation",
    "learning",
    "explanation",
    "follow_up",
}

MUTATING_INTENTS = {
    "task_creation",
    "planning",
    "replanning",
    "active_task_delay",
    "remaining_minutes",
    "recommendation",
    "cancellation",
}

ERROR_LABEL = "__error__"


class MeasuredLLMService:

    def __init__(self, service):

        self.service = service
        self.calls = 0
        self.last_response = None

    def generate(self, request):

        self.calls += 1
        self.last_response = None

        response = self.service.generate(
            request=request,
        )

        self.last_response = response

        return response


def safe_divide(numerator, denominator):

    if denominator == 0:
        return 0.0

    return numerator / denominator


def load_dataset(dataset_path):

    with dataset_path.open(
        encoding="utf-8-sig"
    ) as file:

        dataset = json.load(file)

    cases = dataset["cases"]

    if not cases:
        raise ValueError("Empty dataset")

    ids = set()

    for case in cases:

        case_id = case["id"]

        if case_id in ids:
            raise ValueError(
                f"Duplicated case ID: {case_id}"
            )

        ids.add(case_id)

        if case["expected"] not in LABELS:
            raise ValueError(
                f"Invalid target: {case_id}"
            )

        message = case["message"]

        if not isinstance(message, str):
            raise ValueError(
                f"Invalid message: {case_id}"
            )

        if not 1 <= len(message.strip()) <= 4000:
            raise ValueError(
                f"Invalid message length: {case_id}"
            )

        pending = case.get(
            "awaiting_remaining_minutes",
            False,
        )

        if not isinstance(pending, bool):
            raise ValueError(
                f"Invalid pending state: {case_id}"
            )

        if (
            case["expected"] == "remaining_minutes"
            and not pending
        ):
            raise ValueError(
                f"Missing pending state: {case_id}"
            )

        for message in case.get("history", []):

            if message["role"] not in {
                "user",
                "assistant",
            }:
                raise ValueError(
                    f"Invalid history role: {case_id}"
                )

            if not message["content"].strip():
                raise ValueError(
                    f"Empty history: {case_id}"
                )

    return dataset


def print_dataset_summary(dataset):

    cases = dataset["cases"]

    print("\nDATASET SUMMARY")
    print("=" * 65)

    print("Version:", dataset["version"])
    print("Total cases:", len(cases))

    print("\nCases by category:")

    categories = Counter(
        case["category"] for case in cases
    )

    for category, count in categories.items():
        print(f"  {category:<20} {count:>4}")

    print("\nCases by target:")

    targets = Counter(
        case["expected"] for case in cases
    )

    for label in LABELS:
        print(
            f"  {label:<25} "
            f"{targets[label]:>4}"
        )


def calculate_metrics(results):

    total = len(results)

    correct = sum(
        row["correct"] for row in results
    )

    errors = sum(
        row["predicted"] == ERROR_LABEL
        for row in results
    )

    confusion = Counter(
        (row["expected"], row["predicted"])
        for row in results
    )

    class_metrics = []

    for label in LABELS:

        tp = confusion[(label, label)]

        fp = sum(
            row["predicted"] == label
            and row["expected"] != label
            for row in results
        )

        fn = sum(
            row["expected"] == label
            and row["predicted"] != label
            for row in results
        )

        precision = safe_divide(tp, tp + fp)
        recall = safe_divide(tp, tp + fn)

        f1 = safe_divide(
            2 * precision * recall,
            precision + recall,
        )

        class_metrics.append({
            "label": label,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": tp + fn,
            "predicted_count": tp + fp,
        })

    evaluated_classes = [
        row for row in class_metrics
        if row["support"] > 0
    ]

    operational_tp = sum(
        row["expected"] in OPERATIONAL_INTENTS
        and row["predicted"] in OPERATIONAL_INTENTS
        for row in results
    )

    operational_fp = sum(
        row["expected"] not in OPERATIONAL_INTENTS
        and row["predicted"] in OPERATIONAL_INTENTS
        for row in results
    )

    operational_fn = sum(
        row["expected"] in OPERATIONAL_INTENTS
        and row["predicted"] not in OPERATIONAL_INTENTS
        for row in results
    )

    operational_mismatches = sum(
        row["predicted"] in OPERATIONAL_INTENTS
        and row["expected"] != row["predicted"]
        for row in results
    )

    critical_errors = [
        row for row in results
        if row["critical_error"]
    ]

    latencies = [
        row["latency_seconds"]
        for row in results
    ]

    successful_latencies = [
        row["latency_seconds"]
        for row in results
        if row["predicted"] != ERROR_LABEL
    ]

    macro_f1 = (
        statistics.mean(
            row["f1"]
            for row in evaluated_classes
        )
        if evaluated_classes
        else 0.0
    )

    category_metrics = {}

    for category in sorted({
        row["category"] for row in results
    }):

        subset = [
            row for row in results
            if row["category"] == category
        ]

        category_metrics[category] = {
            "support": len(subset),
            "accuracy": safe_divide(
                sum(row["correct"] for row in subset),
                len(subset),
            ),
        }

    return {
        "total": total,
        "correct": correct,
        "errors": errors,
        "accuracy": safe_divide(correct, total),
        "macro_f1": macro_f1,
        "valid_classification_rate": safe_divide(
            total - errors,
            total,
        ),
        "operational_precision": safe_divide(
            operational_tp,
            operational_tp + operational_fp,
        ),
        "operational_recall": safe_divide(
            operational_tp,
            operational_tp + operational_fn,
        ),
        "operational_false_positives": operational_fp,
        "operational_mismatches": operational_mismatches,
        "critical_errors": len(critical_errors),
        "average_latency_seconds": (
            statistics.mean(latencies)
            if latencies else 0.0
        ),
        "median_latency_seconds": (
            statistics.median(latencies)
            if latencies else 0.0
        ),
        "average_successful_latency_seconds": (
            statistics.mean(successful_latencies)
            if successful_latencies else 0.0
        ),
        "input_tokens": sum(
            row["input_tokens"] for row in results
        ),
        "output_tokens": sum(
            row["output_tokens"] for row in results
        ),
        "total_tokens": sum(
            row["total_tokens"] for row in results
        ),
        "missing_usage_cases": sum(
            not row["usage_available"]
            for row in results
        ),
        "class_metrics": class_metrics,
        "category_metrics": category_metrics,
        "confusion_matrix": {
            expected: {
                predicted: confusion[
                    (expected, predicted)
                ]
                for predicted in LABELS + [ERROR_LABEL]
            }
            for expected in LABELS
        },
    }


def evaluate_case(
    db,
    case,
    user_id,
    classifier,
    measured_llm,
):

    repository = ConversationMessageRepository()

    session_id = f"benchmark-{case['id']}"

    for message in case.get("history", []):

        repository.add(
            db=db,
            session_id=session_id,
            user_id=user_id,
            role=message["role"],
            content=message["content"],
        )

    request = AssistantChatRequest(
        message=case["message"],
        session_id=session_id,
        user_id=user_id,
    )

    measured_llm.last_response = None

    started = time.perf_counter()

    predicted = ERROR_LABEL
    error_type = ""
    should_stop = False

    try:

        result = classifier.classify(
            db=db,
            request=request,
            awaiting_remaining_minutes=case.get(
                "awaiting_remaining_minutes",
                False,
            ),
        )

        predicted = result.intent.value

    except (
        LLMAuthenticationError,
        LLMConfigurationError,
        LLMRateLimitError,
    ) as exc:

        error_type = type(exc).__name__
        should_stop = True

    except LLMServiceError as exc:

        error_type = type(exc).__name__

    elapsed = time.perf_counter() - started

    response = measured_llm.last_response

    usage = (
        response.usage
        if response is not None
        else None
    )

    expected = case["expected"]

    critical_error = (
        predicted in MUTATING_INTENTS
        and predicted != expected
    )

    row = {
        "id": case["id"],
        "category": case["category"],
        "message": case["message"],
        "expected": expected,
        "predicted": predicted,
        "correct": predicted == expected,
        "critical_error": critical_error,
        "error_type": error_type,
        "latency_seconds": round(elapsed, 4),
        "usage_available": usage is not None,
        "input_tokens": (
            usage.input_tokens if usage else 0
        ),
        "output_tokens": (
            usage.output_tokens if usage else 0
        ),
        "total_tokens": (
            usage.total_tokens if usage else 0
        ),
    }

    return row, should_stop


def print_metrics(metrics):

    print("\nFINAL METRICS")
    print("=" * 65)

    for name in [
        "total",
        "correct",
        "errors",
        "operational_false_positives",
        "operational_mismatches",
        "critical_errors",
        "total_tokens",
        "missing_usage_cases",
    ]:

        print(
            f"{name:<38} "
            f"{metrics[name]}"
        )

    for name in [
        "accuracy",
        "macro_f1",
        "valid_classification_rate",
        "operational_precision",
        "operational_recall",
    ]:

        print(
            f"{name:<38} "
            f"{metrics[name]:.2%}"
        )

    print(
        f"{'Average latency':<38} "
        f"{metrics['average_latency_seconds']:.2f}s"
    )

    print("\nCLASSIFICATION REPORT")
    print("=" * 65)

    print(
        f"{'Class':<25}"
        f"{'Precision':>10}"
        f"{'Recall':>9}"
        f"{'F1':>9}"
        f"{'Support':>9}"
    )

    for row in metrics["class_metrics"]:

        print(
            f"{row['label']:<25}"
            f"{row['precision']:>10.3f}"
            f"{row['recall']:>9.3f}"
            f"{row['f1']:>9.3f}"
            f"{row['support']:>9}"
        )

    print("\nCATEGORY REPORT")
    print("=" * 65)

    for category, values in (
        metrics["category_metrics"].items()
    ):

        print(
            f"{category:<20}"
            f"{values['accuracy']:>10.2%}"
            f"  n={values['support']}"
        )

    print("\nCONFUSION MATRIX (nonzero cells)")
    print("=" * 65)

    for expected, predictions in (
        metrics["confusion_matrix"].items()
    ):

        for predicted, count in predictions.items():

            if count:

                print(
                    f"{expected:<25} -> "
                    f"{predicted:<25} {count}"
                )


def save_results(
    dataset,
    dataset_path,
    results,
    metrics,
    planned_cases,
    calls,
    stop_reason,
):

    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d_%H%M%S_%f")

    filename = f"semantic_intents_{timestamp}"

    csv_path = RESULTS_DIR / f"{filename}.csv"
    json_path = RESULTS_DIR / f"{filename}.json"

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(results[0].keys()),
        )

        writer.writeheader()
        writer.writerows(results)

    prompt_service = SemanticIntentPromptService()

    prompt_text = (
        prompt_service.build_system_prompt(False)
        + prompt_service.build_system_prompt(True)
    )

    payload = {
        "timestamp_utc": timestamp,
        "dataset_version": dataset["version"],
        "dataset_filename": dataset_path.name,
        "dataset_sha256": hashlib.sha256(
            dataset_path.read_bytes()
        ).hexdigest(),
        "prompt_sha256": hashlib.sha256(
            prompt_text.encode("utf-8")
        ).hexdigest(),
        "provider": settings.AURA_LLM_PROVIDER,
        "model": settings.AURA_LLM_MODEL,
        "planned_cases": planned_cases,
        "completed_cases": len(results),
        "complete": (
            len(results) == planned_cases
            and not stop_reason
        ),
        "llm_calls_this_run": calls,
        "stop_reason": stop_reason,
        "metrics": metrics,
        "results": results,
    }

    with json_path.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            payload,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print("\nRESULT FILES")
    print(csv_path)
    print(json_path)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--validate-only",
        action="store_true",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=60,
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
    )

    parser.add_argument(
        "--max-total-tokens",
        type=int,
        default=100000,
    )
    parser.add_argument(
        "--resume",
        type=Path,
        default=None,
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASET_PATH,
    )
    args = parser.parse_args()

    if not 1 <= args.limit <= 60:
        parser.error("--limit must be between 1 and 60")

    if not 3 <= args.delay <= 60:
        parser.error("--delay must be between 3 and 60")

    if args.max_total_tokens <= 0:
        parser.error("--max-total-tokens must be positive")

    dataset_path = args.dataset.resolve()

    dataset = load_dataset(dataset_path)

    if args.limit > len(dataset["cases"]):

        parser.error(
            "--limit exceeds dataset size"
        )

    print_dataset_summary(dataset)

    if args.validate_only:

        print("\nOK: Dataset validation")
        return 0

    if settings.AURA_LLM_PROVIDER != "groq":

        raise SystemExit(
            "This benchmark requires Groq mode."
        )

    if not settings.AURA_LLM_EXTERNAL_DATA_ENABLED:

        raise SystemExit(
            "External LLM processing is disabled."
        )

    if not settings.GROQ_API_KEY:

        raise SystemExit(
            "GROQ_API_KEY is not configured."
        )

    cases = dataset["cases"][:args.limit]

    print("\nSEMANTIC INTENT BENCHMARK")
    print("=" * 65)

    print("Provider:", settings.AURA_LLM_PROVIDER)
    print("Model:", settings.AURA_LLM_MODEL)
    print("Database: isolated SQLite in memory")
    print("Cases:", len(cases))
    print("Delay:", args.delay)
    print("Token budget:", args.max_total_tokens)

    measured_llm = MeasuredLLMService(
        get_llm_service()
    )

    classifier = SemanticIntentService(
        llm_service=measured_llm,
    )

    engine = create_engine(
        "sqlite:///:memory:"
    )

    Base.metadata.create_all(engine)

    TestSession = sessionmaker(bind=engine)

    results = []
    cumulative_tokens = 0
    stop_reason = ""

    if args.resume is not None:

        with args.resume.open(
            encoding="utf-8-sig"
        ) as file:

            previous = json.load(file)

        dataset_hash = hashlib.sha256(
            dataset_path.read_bytes()
        ).hexdigest()

        prompt_service = SemanticIntentPromptService()

        prompt_text = (
            prompt_service.build_system_prompt(False)
            + prompt_service.build_system_prompt(True)
        )

        prompt_hash = hashlib.sha256(
            prompt_text.encode("utf-8")
        ).hexdigest()

        expected_metadata = {
            "dataset_sha256": dataset_hash,
            "prompt_sha256": prompt_hash,
            "provider": settings.AURA_LLM_PROVIDER,
            "model": settings.AURA_LLM_MODEL,
        }

        for key, expected_value in (
            expected_metadata.items()
        ):

            if previous.get(key) != expected_value:

                raise ValueError(
                    f"Incompatible resume file: {key}"
                )

        selected_ids = {
            case["id"] for case in cases
        }

        results = [
            row
            for row in previous["results"]
            if row["predicted"] != ERROR_LABEL
            and row["id"] in selected_ids
        ]

        cumulative_tokens = sum(
            row["total_tokens"]
            for row in results
        )

        print(
            f"\nRecovered valid results: {len(results)}"
        )

    completed_ids = {
        row["id"] for row in results
    }

    pending_cases = [
        case for case in cases
        if case["id"] not in completed_ids
    ]

    print(
        f"Pending evaluations: {len(pending_cases)}"
    )

    try:

        with TestSession() as db:

            user = UserDB(
                name="Synthetic benchmark user"
            )

            db.add(user)
            db.commit()
            db.refresh(user)

            for index, case in enumerate(
                pending_cases,
                start=len(results) + 1,
            ):

                if (
                    cumulative_tokens
                    >= args.max_total_tokens
                ):

                    stop_reason = "token_budget"
                    break

                row, should_stop = evaluate_case(
                    db=db,
                    case=case,
                    user_id=user.id,
                    classifier=classifier,
                    measured_llm=measured_llm,
                )

                results.append(row)

                cumulative_tokens += row["total_tokens"]

                status = (
                    "OK" if row["correct"]
                    else "FAIL"
                )

                print(
                    f"[{index:02}/{len(cases):02}] "
                    f"{case['id']} {status:<4} | "
                    f"{row['expected']} -> "
                    f"{row['predicted']} | "
                    f"{row['latency_seconds']:.2f}s | "
                    f"{row['total_tokens']} tokens",
                    flush=True,
                )

                if should_stop:

                    stop_reason = row["error_type"]
                    break

                if not row["usage_available"]:

                    stop_reason = "missing_token_usage"
                    break

                if index < len(cases):

                    time.sleep(args.delay)

    except KeyboardInterrupt:

        stop_reason = "manual_interruption"

    finally:

        engine.dispose()

    if not results:

        print("No completed evaluations.")
        return 1

    metrics = calculate_metrics(results)

    print_metrics(metrics)

    print("\nMISCLASSIFIED CASES")
    print("=" * 65)

    for row in results:

        if not row["correct"]:

            print(
                f"{row['id']}: {row['message']}"
            )

            print(
                f"  Expected: {row['expected']}"
            )

            print(
                f"  Predicted: {row['predicted']}"
            )

            print(
                f"  Critical: {row['critical_error']}"
            )

    save_results(
        dataset=dataset,
        dataset_path=dataset_path,
        results=results,
        metrics=metrics,
        planned_cases=len(cases),
        calls=measured_llm.calls,
        stop_reason=stop_reason,
    )
    if stop_reason:

        print("\nPARTIAL EVALUATION:", stop_reason)
        return 1

    print("\nOK: Evaluation completed")

    return 0


if __name__ == "__main__":

    raise SystemExit(main())