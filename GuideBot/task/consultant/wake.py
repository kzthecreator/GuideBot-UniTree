"""Task1 completion requires the full repeated keyword, not the initial wake."""
EXIT_KEYWORD = '小波小波'


def configure_exit(prepared):
    # Do not mutate the shared frontend config or the separate initial-wake stage.
    prepared['audio'] = dict(prepared['audio'], listen_wake=True,
                             wake_words=[EXIT_KEYWORD], wake_hotwords='小波 小波小波')
