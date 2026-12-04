from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class DemoDataset:
    key: str
    label: str
    description: str
    database: str
    username: str
    business_context: str


DEMO_DATASETS = {
    "eeg": DemoDataset(
        key="eeg",
        label="EEG",
        description="Synthetic EEG research data",
        database="askmydata_eeg_public_demo",
        username="eeg_demo_readonly",
        business_context=(
            "This dataset contains synthetic electroencephalography "
            "(EEG) research data, including participants, evaluations, "
            "diagnoses, and EEG measurements. "
            "It does not contain real patient data. "
            "EEG measurements describe physiological signals and must "
            "not be interpreted as clinical outcomes or indicators "
            "of better or worse health without an explicit definition. "
            "Participants and evaluations are distinct analytical entities."
        ),
    ),
    "pagila": DemoDataset(
        key="pagila",
        label="Pagila",
        description="Film rental data",
        database="pagila",
        username="pagila_readonly",
        business_context=(
            "This dataset represents a film rental business, including "
            "customers, films, stores, rentals, and payments. "
            "Rental dates and payment dates represent distinct business "
            "events and may differ. "
            "Revenue and rental activity are distinct concepts. "
            "When analyzing revenue over a period, the period may refer "
            "to the payment date or the associated rental date. "
            "This distinction can materially affect the results. "
            "Monetary amounts have no explicitly established currency."
        ),
    ),
    "olist": DemoDataset(
        key="olist",
        label="Olist",
        description="Brazilian e-commerce data",
        database="olist",
        username="olist_readonly",
        business_context=(
            "This dataset contains Brazilian e-commerce marketplace "
            "data, including orders, customers, sellers, products, "
            "payments, and reviews. "
            "Monetary amounts are expressed in Brazilian reais (BRL). "
            "Orders, order items, and payments represent distinct "
            "analytical entities. "
            "Product prices and freight charges are separate amounts. "
            "Order status and the definition of revenue are relevant "
            "to the interpretation of commercial indicators."
        ),
    ),
    "badminton": DemoDataset(
        key="badminton",
        label="Badminton",
        description="International badminton match results",
        database="badminton",
        username="badminton_readonly",
        business_context=(
            "This dataset contains international competitive badminton "
            "match results. All matches are badminton matches. "
            "Disciplines represent event categories within badminton: "
            "men's singles (MS), women's singles (WS), "
            "men's doubles (MD), women's doubles (WD), "
            "and mixed doubles (XD). "
            "Badminton is the overall domain of the dataset, "
            "not a discipline or a value requiring a filter. "
            "Player nationalities and countries of representation "
            "are not available in the dataset. "
            "Country information refers to tournament locations, "
            "not player nationalities. "
            "Statistics by player nationality or country of "
            "representation cannot be calculated from this dataset. "
            "Player nationalities must not be inferred from player names, "
            "tournament locations or external knowledge."
        ),
    ),
}


def get_demo_dataset_connection(dataset_key: str) -> dict:
    """Resolve an allowed demo dataset to its server-side connection settings."""
    dataset = DEMO_DATASETS.get(dataset_key)

    if dataset is None:
        raise ValueError("Unknown demo dataset.")

    password_env_names = {
        "eeg": "DEMO_EEG_PASSWORD",
        "pagila": "DEMO_PAGILA_PASSWORD",
        "olist": "DEMO_OLIST_PASSWORD",
        "badminton": "DEMO_BADMINTON_PASSWORD",
    }

    import os

    password = os.environ.get(password_env_names[dataset_key])

    if not password:
        raise ImproperlyConfigured(
            f"Missing password configuration for demo dataset: {dataset_key}"
        )

    return {
        "host": settings.DEMO_DB_HOST,
        "port": settings.DEMO_DB_PORT,
        "database": dataset.database,
        "username": dataset.username,
        "password": password,
    }


def get_demo_dataset_business_context(dataset_key: str) -> str:
    """Return the server-defined business context for a demo dataset."""
    dataset = DEMO_DATASETS.get(dataset_key)

    if dataset is None:
        raise ValueError("Unknown demo dataset.")

    return dataset.business_context
