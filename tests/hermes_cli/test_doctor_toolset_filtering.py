import hermes_cli.doctor as doctor_mod


def test_get_configured_toolset_names_collects_root_and_platform_toolsets(monkeypatch):
    monkeypatch.setattr(
        doctor_mod,
        "load_config",
        lambda: {
            "toolsets": ["hermes-cli", "browser"],
            "platform_toolsets": {
                "cli": ["browser", "terminal"],
                "discord": ["hermes-discord"],
            },
        },
    )

    configured = doctor_mod._get_configured_toolset_names()

    assert configured == {"hermes-cli", "browser", "terminal", "hermes-discord"}


def test_doctor_api_issue_candidates_ignores_disabled_optional_toolsets():
    unavailable = [
        {"name": "rl", "env_vars": ["TINKER_API_KEY", "WANDB_API_KEY"]},
        {"name": "web", "env_vars": ["TAVILY_API_KEY"]},
        {"name": "homeassistant", "env_vars": []},
    ]

    candidates = doctor_mod._doctor_api_issue_candidates(
        unavailable,
        configured_toolsets={"browser", "web", "terminal"},
    )

    assert candidates == [{"name": "web", "env_vars": ["TAVILY_API_KEY"]}]
