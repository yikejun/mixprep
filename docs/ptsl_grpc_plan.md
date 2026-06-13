# PTSL gRPC Mix Template Read Plan

## SDK Findings

- PTSL exposes a single gRPC service, `ptsl.PTSL`, with `SendGrpcRequest(Request)` and `SendGrpcStreamingRequest(Request)`.
- Each `Request` has a `RequestHeader.command` enum and a `request_body_json` string. Each `Response` returns `response_body_json` or `response_error_json`.
- Direct Python gRPC clients must call `CId_RegisterConnection` first and keep the returned `session_id`; the C++ wrapper normally hides this detail.
- The local Pro Tools PTSL server is expected at `localhost:31416`.
- If Pro Tools is listening on `31416` but MixPrep reports that the local TCP connection was denied by OS or sandbox permissions, the client process itself cannot open the loopback socket. In that case, restarting templates or repeatedly opening/closing Pro Tools sessions will not help; run MixPrep from an environment with local TCP permission or outside the restricted sandbox.

## Useful Read Commands

- `CId_HostReadyCheck`: confirm Pro Tools is ready for PTSL commands.
- `CId_GetPTSLVersion`: confirm host/client API compatibility.
- `CId_GetSessionName`, `CId_GetSessionPath`, `CId_GetSessionIDs`: identify the open session/template.
- `CId_GetTrackList`: read track names, ids, types, formats, colors, folders, timebase, heights, and attributes.
- `CId_GetTrackMainOutputAssignments`: read routing for discovered tracks.
- `CId_GetTrackPlaylists`: read playlist structure when needed.
- `CId_GetColorPalette`: map color indexes/values if color normalization is needed.
- `CId_GetMemoryLocations`: read markers and arrangement landmarks.
- `CId_GetSessionAudioFormat`, `CId_GetSessionSampleRate`, `CId_GetSessionBitDepth`, `CId_GetSessionTimeCodeRate`: read session-level template settings.

## Proposed Flow

1. Open Pro Tools and the target mix template/session.
2. Connect to `localhost:31416` with `grpc.insecure_channel`.
3. Send `CId_RegisterConnection` with MixPrep company/application names.
4. Run `CId_HostReadyCheck`; stop if `is_host_ready` is false.
5. Run `CId_GetPTSLVersion` and log the host API version.
6. Run `CId_GetTrackList` with `TLFilter_All` and pagination `{ "limit": 0, "offset": 0 }`.
7. Normalize tracks into MixPrep's internal model keyed by stable track id, keeping name, type, format, folder, color, index, and attributes.
8. Follow up with routing/color/session commands only for data not returned by `GetTrackList`.

## Script

Use:

```bash
.venv/bin/python -m mixprep.cli preset index-current --label atmos --output testing/template_index_atmos_live.json --host 127.0.0.1
```

The command writes MixPrep's normalized template index, including track type, channel count, parent folder, output signal path id, and inferred receiver roles.

Connectivity diagnostics are also available through:

```bash
mixprep session status --host 127.0.0.1 --port 31416
```

The client now performs a TCP preflight before waiting for gRPC readiness so permission blocks are reported directly instead of looking like generic PTSL timeouts.
