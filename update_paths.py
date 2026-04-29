import os

src_list = r"C:\Users\ericr\source\repos\media-harvest\projects\voice-clone-target\datasets\weaponized_autism\output.list"
dest_dir = r"C:\Users\ericr\source\repos\ai_audio_tools\GPT-SoVITS\GPT-SoVITS-v3lora-20250228\raw\weaponized_autism"
dest_list = os.path.join(dest_dir, "weaponized_autism.list")
new_wavs_base = r"C:\Users\ericr\source\repos\ai_audio_tools\GPT-SoVITS\GPT-SoVITS-v3lora-20250228\raw\weaponized_autism\wavs"

# Ensure forward slashes for the list file
new_wavs_base_fs = new_wavs_base.replace('\\', '/')

with open(src_list, 'r', encoding='utf-8') as f:
    lines = f.readlines()

updated_lines = []
for line in lines:
    if '|' in line:
        parts = line.split('|')
        filename = os.path.basename(parts[0])
        new_path = f"{new_wavs_base_fs}/{filename}"
        parts[0] = new_path
        updated_lines.append('|'.join(parts))

with open(dest_list, 'w', encoding='utf-8') as f:
    f.writelines(updated_lines)

print(f"Updated list written to: {dest_list}")
