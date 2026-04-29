# NemoClaw: Agent Mode Configs

This directory contains pre-baked configurations for local AI "Agent Mode" (coding-assistants) running alongside `media-harvest`.

By default, `media-harvest` is a CLI tool, but with these configs, you can use specialized high-parameter models for autonomous refactoring and maintenance.

## 🛠️ Choice of Models

### 1. **RTX 5090 / High-VRAM Blackwell (Elite Mode)**

- **Model**: `nemotron-3-super:120b-q4_K_M`
- **Config**: `Modelfile.nemotron-120b.5090`
- **Hardware**: This uses a "split-load" offloading ~62 layers to GPU and overflowing to system RAM. Requires ~32GB VRAM + ~40GB high-speed system RAM.
- **Goal**: Deep, highly intelligent logic for massive multi-file refactors.

### 2. **RTX 3090 / 4090 / 5090 (Pro Mode - *Recommended*)**

- **Model**: `qwen3.5-27b-q4_K_M`
- **Config**: `Modelfile.qwen-27b.pro`
- **Hardware**: Fully resident in 24GB-32GB VRAM. Fast, dense, and top-rated.
- **Goal**: High-precision autonomous tool use. **#1 Overall on PinchBench** for OpenClaw agents.

### 3. **Standard Desktop (8GB - 16GB VRAM)**

- **Model**: `nemotron-3-nano:4b`
- **Config**: `Modelfile.nemotron-4b.standard`
- **Hardware**: Fully resident on a single RTX 30/40 series card. Extremely fast, low latency for small tasks.
- **Goal**: Proactive testing, doc generation, and single-file repairs.

## 🚀 How to Activate

### Step 1: Initialize your model

Choose your Modelfile and run:

`ollama create my-claw -f ./agent_configs/Modelfile.qwen-27b.pro`

### Step 2: Configure VS Code (Antigravity Extension)

Update your `.vscode/settings.json` to point to the local instance:

```json
{
  "antigravity.agent.primaryModel": "local/my-claw",
  "nemo.openshell.enforce_sandbox": "strict"
}
```

### Step 3: Run missions

Feed mission files (like `./agent_configs/mission_example.md`) directly into the agent chat in the IDE to trigger autonomous execution.
