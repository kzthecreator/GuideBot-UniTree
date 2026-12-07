# Qwen Audio 3.1 Realtime Flash: official source audit (2026-12-07)

Scope: public official Alibaba Cloud documentation fetched with unauthenticated HTTP GET only. No inference, credentials, installation, microphone, playback, robot or runtime code changes. Read current AGENT_HANDOFF opening first. This is documentary confirmation, not account availability or performance validation.

## Exact model identity (confirmed)

The user's wording “qwen-audio-3.1-realtime flash” corresponds to the official **`qwen-audio-3.1-realtime-flash`**. Do not silently substitute an Omni model.

Official catalog: https://help.aliyun.com/zh/model-studio/models lists `qwen-audio-3.1-realtime-flash` with “语音转语音” and links to the model-specific page:
https://help.aliyun.com/zh/model-studio/qwen-audio-3-1-realtime-flash

Model page quotes:

> “实时双工语音对话模型，支持文本和音频输入输出、工具调用、联网搜索及声音复刻。”

> “模型 ID … qwen-audio-3.1-realtime-flash”

It lists Beijing and Singapore price/limit tables, WebSocket/WebRTC/AOQ access, default voice `longanqian_v3.1`, no `enable_thinking`, `server_vad`, `smart_turn`, `smart_turn_v2` (recommended), and push-to-talk. Context 262144 tokens; maximum input 245760/output 16384; audio history 50 rounds/300 seconds. RPM 60 and TPM 100000 in both regions; WebSocket RPM counts connection attempts, not response count. No separate concurrent connection limit is listed. These are published specifications, not measurements or guarantees for this user's key.

## Correct model family and important warning

The original suggested URL https://help.aliyun.com/zh/model-studio/qwen-omni-realtime rendered an actual 404 page. Some guessed `*-api` URLs return HTTP 200 with no genuine documentation. HTTP success alone is insufficient evidence.

https://help.aliyun.com/zh/model-studio/realtime documents **Omni**, currently `qwen3.8-omni-flash-realtime` and `qwen3.5-omni-{plus,flash}-realtime`; its tools/search incompatibility and `semantic_vad` settings MUST NOT be copied onto Qwen-Audio 3.1. No alias, rename, or deprecation relationship between `qwen-audio-3.1-realtime-flash` and these Omni IDs was established by these sources.

## Endpoints and authentication (confirmed)

Model-specific WebSocket reference:
https://help.aliyun.com/zh/model-studio/audio-realtime-websocket-access

> “适用模型：qwen-audio-3.1-realtime-plus、qwen-audio-3.1-realtime-flash、qwen-audio-3.0-realtime-plus、qwen-audio-3.0-realtime-flash。”

Recommended Beijing endpoint:
`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash`

Recommended Singapore endpoint:
`wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash`

Replace `{WorkspaceId}` with the actual regional workspace ID. WebSocket handshake header: `Authorization: Bearer <your_api_key>`. Optional `user-agent` and `X-DashScope-WorkSpace` are documented. Missing/invalid key produces handshake HTTP 401/403. Use the matching region/workspace key; no key was read or tested.

The reference recommends migration from `dashscope.aliyuncs.com` (Beijing) / `dashscope-intl.aliyuncs.com` (Singapore) and explicitly says “现有域名仍可正常使用”. This is not a reason to infer extra regions such as US/Virginia; those were not confirmed for this model.

## Audio wire format (confirmed)

Guide: https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-user-guides

Client event specification: https://help.aliyun.com/zh/model-studio/fun-audiochat-client-events

> `input_audio_format`: “当前仅支持 pcm（16kHz 16bit 单声道），为默认值。”

> `output_audio_format`: “当前仅支持 pcm（24kHz 16bit 单声道），为默认值。”

Input audio uses `input_audio_buffer.append` with Base64 audio. Streaming output uses `response.audio.delta` plus `response.audio_transcript.delta`; final completion `response.done`. The guide examples send raw PCM (`np.int16`), not WAV container bytes. The audited format text does not explicitly state endian; do not claim a separate endian guarantee beyond its signed-16-bit examples without another primary source.

## Turn handling (confirmed)

`session.update.session.turn_detection` controls interaction:

- `{ "type": "server_vad" }`: acoustic detection; service detects end and automatically triggers inference.
- `{ "type": "smart_turn_v2" }`: recommended semantic turn mode; `smart_turn` also supported. Filters meaningless vocalizations/background responses. Speaker enhancement is documented for both smart modes.
- `null`: push-to-talk/manual. Send audio, `input_audio_buffer.commit`, then `response.create`.

Client event quote:

> “仅 push-to-talk 模式。将缓冲区音频提交为一条用户消息。提交后不会自动触发推理，需要发送 response.create 手动触发。server_vad / smart_turn / smart_turn_v2 模式下此事件被忽略。”

Client events document `threshold` and `silence_duration_ms` under turn detection; silence-duration setting only applies to server_vad, not smart modes. Do not infer that an EOF/key event is automatically meaningful to semantic mode. Input format and turn mode must be set before first audio (IDLE).

## Function calling and built-in web search (confirmed, compatible)

Model page explicitly states:

> “联网搜索通过 enable_search 开启，可与 Function Calling 同时启用。”

This directly contradicts the restrictions of the separate Omni family and is why model-specific docs matter. `session.tools` declares function definitions. Model returns function calls; client executes actual functions and writes `conversation.item.create` with `function_call_output`, then `response.create` for follow-up inference. This permits retaining local guide/action/search tools; it is not proof that any particular local tool has been tested.

`enable_search: true` enables provider built-in search; guide describes autonomous choice based on real-time questions and source return. Current project may instead retain its existing custom search tool. Model supports both; behavior, quality, billing, latency and tool reliability require separate explicit test authorization, not assumptions from specification.

## Speech speed control (confirmed)

Client events (`fun-audiochat-client-events`) list **`session.speech_rate`**:

> “模型音频输出语速。取值范围：[0.5, 2.0]，默认值：1.0。值越小，语速越慢；值越大，语速越快。适用于 qwen-audio-3.1-realtime-plus、qwen-audio-3.1-realtime-flash、qwen-audio-3.0-realtime-plus、qwen-audio-3.0-realtime-flash。”

Thus a faster runtime voice can use a documented parameter, e.g. `speech_rate: 1.2`, rather than relying solely on prompt wording. No quality/latency or intelligibility guarantee was measured.

## Documentation conflict: voice interruption

The exact Flash model page states **“语音打断 不支持”**. The shared guide/WebSocket reference describes VAD-triggered cancellation and semantic-mode interruption generally, and client events allow `response.cancel`. These generic descriptions do not override the exact Flash capability row. Treat automatic speech interruption as unconfirmed/unsupported for Flash pending official clarification or an explicitly authorized test. Explicit client cancellation is separately documented; do not represent it as proof of autonomous speech interruption.

## Limits of this audit

No authenticated model listing, console permission check, handshake, billed inference, real recording replay, end-to-end tool run, time-to-first-audio, speech-rate quality or hardware test was performed. Exact model ID and published Beijing/Singapore availability are confirmed by primary public sources; actual entitlement, snapshots, quota and latency remain unverified. No evidence was found that the user's name was invalid; the hyphenated ID above is explicitly in the official catalog.

## Supplemental server-event audit for replay adapter (2026-12-07)

Official family server reference:
https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-server-events
The alternate https://help.aliyun.com/zh/model-studio/fun-audiochat-server-events returned the same document content. Read-only public GET only; no authenticated inference.

### ASR and commit correlation, ordering limits

- Exact ASR final event: `conversation.item.input_audio_transcription.completed`, with `item_id`, `content_index`, **`transcript`**. It writes final text into the corresponding item's transcript.
- Exact ASR delta event: `conversation.item.input_audio_transcription.delta`, with `item_id`, `content_index`, **`text` and `stash`** (not a generic `delta` string). `text` is determined text; `stash` is tentative text. Preserve raw events rather than assume each `text` is an append-only fragment.
- `input_audio_buffer.committed` means audio was submitted (manual or automatic VAD) and contains `item_id` / `previous_item_id`.
- `input_audio_buffer.speech_started.item_id` is documented as the ID of the item that will eventually be submitted. This permits correlation before actual commit.
- Under smart modes, `speech_stopped.reason="turn_invalid"` means invalid/nonsemantic turn and no inference. Ambient transcription uses `conversation.item.ambient_audio_transcription.delta` / `.completed`; **it is not attached to a conversation item and is not written into context**.

The WebSocket interaction narrative describes speech_started and streaming ASR, then speech_stopped/committed/conversation.item.created, followed by response. **The audited docs do not establish a strict ASR `.completed` versus `.committed` ordering guarantee for smart_turn_v2.** An implementation should correlate by `item_id`, allow the final transcript to arrive before or after commit/response creation, and not overwrite event history to pretend the sequence was guaranteed.

### Session acknowledgement

Server-reference quote for `session.updated`:

> “收到 session.update 请求后，若处理成功，则返回此事件，携带更新后的完整会话配置；若出错，则返回 error 事件。”

Thus it is the documented acknowledgement of successful configuration and claims complete updated session state. However, its illustrative schema/sample still uses an old beta model and omits newer optional settings such as speech_rate/search. Do not infer that all modern optional request keys must be byte-for-byte echoed: retain requested configuration plus raw server acknowledgement and flag absent fields as unconfirmed by echo, rather than rewriting omitted values as false/default. Wait for `session.updated` before first audio; fail/report `error` during setup.

### Search sources and count: no separate event required

The family user guide (https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-user-guides, “读取搜索来源与计量”) explicitly locates results on **`response.done.response`**:

- `search_info.search_results`: array with `index`, `title`, `url`.
- `usage.plugins.search.count`: actual search count; source item count is not invocation count.
- `usage.plugins.search.strategy`: `agent`.

Enable `session.search_options.enable_source=true` in addition to `enable_search=true` to request sources. No separate `web_search.*` event name is established in these audited references. The server-reference response.done table documents plugin count/strategy but omits `search_info`; the guide gives the latter explicitly, so preserve raw response objects too.

### Completion status is not proof of audible answer

`response.done.response.status="completed"` means “正常完成”; `failed` is described as LLM/TTS error; `cancelled` has turn/client cancellation reasons. `response.output` can contain function-call items or message content, and configured `["text"]` output is valid. Consequently completed tool-only or explicitly text-only responses need not contain audio. For `["text","audio"]` with an actual assistant answer, the docs do not explicitly promise that completed implies nonempty audio and do not explicitly authorize treating a silent answer as successful audible output. Count real `response.audio.delta` decoded byte length separately. A final transcript or content_part alone is not audio bytes; `response.audio.done` contains no audio payload.

### Audio history and automatic truncation

Family guide quote:

> “模型会维护对话历史上下文，当对话轮次或累计音频时长超过以下限制时，将自动丢弃更早的历史信息。最大时长指模型上下文中能保留的音频累计时长上限。”

For exact 3.1 Flash, limits are 50 rounds / 300 seconds. `max_history_turns` defaults to 20, configurable 1–50, and controls historical QA rounds consulted for inference. The docs do not say that a connection terminates at 300 seconds, nor that local replay should split sessions at that threshold. They also do not fully specify input-only versus generated-audio accounting or whether retained text preserves every detail of discarded audio. Report automatic provider history truncation as a potential comparability limit for a long continuous 20-question run, not an inference failure or evidence that all original audio remains in model context.
