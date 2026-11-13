"""Settings of the agent, read in one place (a bottom layer: imports nothing else from seo_agents).

    config.py      every setting that is not a credential, with its value (an environment variable of the same name
                   overrides it for one run), and the typed readers setting_text / setting_int / setting_flag ...
    env_config.py  the credentials (API keys, tokens, passwords, account ids) read from the .env file at call time,
                   one accessor per credential, plus the .env loading helpers of the stage command lines
"""
