"""Factory for the shared chat client (Azure OpenAI via the MAF OpenAI client).

Uses ``OpenAIChatCompletionClient`` (the classic Chat Completions surface) —
not ``OpenAIChatClient``, which targets the newer Responses API and 404s on
deployments / api-versions that don't expose ``/openai/v1/responses``.
"""
import os
from azure.identity import DefaultAzureCredential
from agent_framework_openai import OpenAIChatCompletionClient


def build_chat_client() -> OpenAIChatCompletionClient:
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
    if not endpoint:
        raise ValueError("AZURE_OPENAI_ENDPOINT is required.")

    api_key = os.getenv("AZURE_OPENAI_API_KEY")
    if api_key:
        return OpenAIChatCompletionClient(
            model=deployment,
            azure_endpoint=endpoint,
            api_version=api_version,
            api_key=api_key,
        )

    return OpenAIChatCompletionClient(
        model=deployment,
        azure_endpoint=endpoint,
        api_version=api_version,
        credential=DefaultAzureCredential(),
    )
