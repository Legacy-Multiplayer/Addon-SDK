# Legacy Plugin SDK

Shared C/C++17 SDK for Legacy Multiplayer server plugins. This repository uses `main` and addon API version **1**. The exact native layout/export fingerprint must match the server; rebuild plugins when updating the pinned SDK revision.

## Automatic Lua signatures

`legacy_plugin(...)` generates `<target>.d.lua` and `<target>.api.json` in
`build/lua/<configuration>/` during the build. Keep using typed registrations:

```cpp
Function("greet", [](int playerId, std::optional<std::string> name)
{
    return name.value_or("Player");
});
```

The generator obtains names, parameters and return types from Clang's parsed C++
types. It does not load the addon or run `OnLoad`. There is no second handwritten
Lua signature to maintain. Descriptions and examples are not required.

Use Python 3.10 or newer. Install the build-only dependency with
`python -m pip install -r SDK/tools/requirements.txt` from a consumer project.
Windows also needs Visual Studio C++ tools and compatible LLVM headers/runtime;
set `LIBCLANG_FILE` to a newer `libclang.dll` when using a recent MSVC toolset.
An LLVM installation under Program Files is detected automatically. The bundled
libclang works with the Linux CI toolchain. Server users need neither Python nor LLVM.

Scalar types, strings, optional values, tuples, SDK tables, values and callbacks
are supported. Opaque tables remain `table`; untyped values remain `any`.
Raw registrations require a small `lua-api.json` override because their C callback
does not describe the Lua signature:

```json
{
  "functions": {
    "rawExample": {
      "parameters": [{"name": "input", "type": "string"}],
      "returns": "boolean"
    }
  }
}
```

Overrides can also refine table or callback types. Event subscriptions are not
published as new Lua functions. Unresolved types/registrations fail generation
instead of inventing hints. `SDK_GENERATE_LUA=OFF` allows a local binary-only build;
release packaging requires generated definitions. Native API version and layout
fingerprint remain unchanged.

`tools/lmp_release.py` adds definitions and checksummed LMP descriptors to release
archives. Addons-Template contains the complete Windows/Linux workflow. Update
the SDK submodule first, then pin that same SDK commit in consumer repositories.

## Include once

```cpp
#include "SDK/Plugin.h"

class CExample final : public SDK::CPlugin
{
    bool OnLoad() override
    {
        Function("echo", [](SDK::CTable options)
        {
            return options;
        });

        return true;
    }
};

REGISTER_PLUGIN(CExample)
```

`SDK/Plugin.h` is the managed entry point. `SDK/API.h` is the C-compatible API descriptor. Native player, actor, vehicle, object and other services have their own headers under `SDK/Native`. Focused C++ headers provide table/value conversion, callbacks, tasks, logging, files, configuration and checked entity references.

Use this repository as a pinned Git submodule. Consumer projects add `SDK` with CMake and link `Legacy::SDK`; the shared `cmake/Plugin.cmake` helper defines `legacy_plugin`. Build with a 32-bit toolchain matching Legacy Server.

```sh
git clone --recurse-submodules https://github.com/Legacy-Multiplayer/Addon-SDK.git
# For an existing checkout:
git submodule update --init --recursive
```

Owned table data can cross worker boundaries. Lua callbacks run on the main thread and are invalidated when their script, addon or Lua runtime is released. Full examples and lifecycle documentation are maintained in [Addons-Template](https://github.com/Legacy-Multiplayer/Addons-Template). The SDK does not contain the server implementation or link another Lua runtime into plugins.
