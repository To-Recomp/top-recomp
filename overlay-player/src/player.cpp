// SPDX-License-Identifier: GPL-3.0-only
//
// See torec_player.h. The window, the picture (a texture blitted to the window: nearest at whole multiples, or linear), the
// keyboard and the SDL gamepads read through the bindings of settings.toml, and the shared settings overlay with the
// Host it needs (devices, key capture). The settings it applies live are video/fullscreen, video/scale, video/filter and
// audio/volume; video/stats and overlay/language are the overlay's own.
#include "torec_player.h"

#include <SDL3/SDL.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "torecomp/overlay/overlay.h"

namespace ov = torecomp::overlay;

namespace {

constexpr int kActionCount = 14;
// The controls of the emulation, after the console's own: held fast-forward, and the two state actions (one press each).
constexpr int kBindCount = kActionCount + 3;
constexpr int kFastForward = kActionCount, kStateSave = kActionCount + 1, kStateLoad = kActionCount + 2;
const char* const kActions[kBindCount] = {"up", "down", "left", "right", "south", "east", "west", "north", "l1", "r1", "l2", "r2", "start", "select",
                                          "fast_forward", "state_save", "state_load"};

// What a key means when neither the file nor the manifest says (no manifest at all): the defaults of the manifest.
const char* const kDefaultKeys[kBindCount] = {"Up", "Down", "Left", "Right", "Z", "X", "A", "S", "Q", "W", "E", "R", "Return", "Right Shift|Backspace",
                                              "Tab", "F5", "F7"};
const char* const kDefaultPad[kBindCount] = {"D-pad Up|Left Stick Up", "D-pad Down|Left Stick Down", "D-pad Left|Left Stick Left", "D-pad Right|Left Stick Right",
                                             "A", "B", "X", "Y", "LB", "RB", "LT", "RT", "Start", "Back", "", "", ""};

constexpr int kStick = 16384;  // half the travel of a stick or a trigger

struct PadInput {
    bool axis = false;
    int id = 0;    // SDL_GamepadButton or SDL_GamepadAxis
    int sign = 1;  // axis: the direction that counts
};

bool parse_pad_name(const std::string& name, PadInput& out) {
    struct Entry {
        const char* name;
        bool axis;
        int id, sign;
    };
    static const Entry table[] = {
        {"A", false, SDL_GAMEPAD_BUTTON_SOUTH, 1},          {"Cross", false, SDL_GAMEPAD_BUTTON_SOUTH, 1},
        {"B", false, SDL_GAMEPAD_BUTTON_EAST, 1},           {"Circle", false, SDL_GAMEPAD_BUTTON_EAST, 1},
        {"X", false, SDL_GAMEPAD_BUTTON_WEST, 1},           {"Square", false, SDL_GAMEPAD_BUTTON_WEST, 1},
        {"Y", false, SDL_GAMEPAD_BUTTON_NORTH, 1},          {"Triangle", false, SDL_GAMEPAD_BUTTON_NORTH, 1},
        {"LB", false, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, 1}, {"RB", false, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, 1},
        {"Start", false, SDL_GAMEPAD_BUTTON_START, 1},      {"Back", false, SDL_GAMEPAD_BUTTON_BACK, 1},
        {"L3", false, SDL_GAMEPAD_BUTTON_LEFT_STICK, 1},    {"R3", false, SDL_GAMEPAD_BUTTON_RIGHT_STICK, 1},
        {"D-pad Up", false, SDL_GAMEPAD_BUTTON_DPAD_UP, 1}, {"D-pad Down", false, SDL_GAMEPAD_BUTTON_DPAD_DOWN, 1},
        {"D-pad Left", false, SDL_GAMEPAD_BUTTON_DPAD_LEFT, 1}, {"D-pad Right", false, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, 1},
        {"LT", true, SDL_GAMEPAD_AXIS_LEFT_TRIGGER, 1},     {"RT", true, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER, 1},
        {"Left Stick Up", true, SDL_GAMEPAD_AXIS_LEFTY, -1},    {"Left Stick Down", true, SDL_GAMEPAD_AXIS_LEFTY, 1},
        {"Left Stick Left", true, SDL_GAMEPAD_AXIS_LEFTX, -1},  {"Left Stick Right", true, SDL_GAMEPAD_AXIS_LEFTX, 1},
        {"Right Stick Up", true, SDL_GAMEPAD_AXIS_RIGHTY, -1},  {"Right Stick Down", true, SDL_GAMEPAD_AXIS_RIGHTY, 1},
        {"Right Stick Left", true, SDL_GAMEPAD_AXIS_RIGHTX, -1}, {"Right Stick Right", true, SDL_GAMEPAD_AXIS_RIGHTX, 1},
    };
    for (const Entry& e : table)
        if (name == e.name) {
            out = {e.axis, e.id, e.sign};
            return true;
        }
    return false;
}

// The name a capture answers for a button or a stick movement, in the launcher's vocabulary (the inverse of the table above).
const char* pad_button_name(Uint8 button) {
    switch (button) {
        case SDL_GAMEPAD_BUTTON_SOUTH: return "A";
        case SDL_GAMEPAD_BUTTON_EAST: return "B";
        case SDL_GAMEPAD_BUTTON_WEST: return "X";
        case SDL_GAMEPAD_BUTTON_NORTH: return "Y";
        case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: return "LB";
        case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: return "RB";
        case SDL_GAMEPAD_BUTTON_START: return "Start";
        case SDL_GAMEPAD_BUTTON_BACK: return "Back";
        case SDL_GAMEPAD_BUTTON_LEFT_STICK: return "L3";
        case SDL_GAMEPAD_BUTTON_RIGHT_STICK: return "R3";
        case SDL_GAMEPAD_BUTTON_DPAD_UP: return "D-pad Up";
        case SDL_GAMEPAD_BUTTON_DPAD_DOWN: return "D-pad Down";
        case SDL_GAMEPAD_BUTTON_DPAD_LEFT: return "D-pad Left";
        case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: return "D-pad Right";
        default: return nullptr;
    }
}

const char* pad_axis_name(Uint8 axis, Sint16 value) {
    if (value > -kStick && value < kStick) return nullptr;
    const bool positive = value > 0;
    switch (axis) {
        case SDL_GAMEPAD_AXIS_LEFTX: return positive ? "Left Stick Right" : "Left Stick Left";
        case SDL_GAMEPAD_AXIS_LEFTY: return positive ? "Left Stick Down" : "Left Stick Up";
        case SDL_GAMEPAD_AXIS_RIGHTX: return positive ? "Right Stick Right" : "Right Stick Left";
        case SDL_GAMEPAD_AXIS_RIGHTY: return positive ? "Right Stick Down" : "Right Stick Up";
        case SDL_GAMEPAD_AXIS_LEFT_TRIGGER: return positive ? "LT" : nullptr;
        case SDL_GAMEPAD_AXIS_RIGHT_TRIGGER: return positive ? "RT" : nullptr;
        default: return nullptr;
    }
}

// The strings of a TOML value that is a string or an array of strings, each split at '|': the names of a binding.
std::vector<std::string> binding_names(const std::string& toml) {
    std::vector<std::string> out;
    std::string cur;
    bool in = false;
    // The manifest's defaults come as plain text ("Right Shift|Backspace"), the file's values as TOML strings.
    if (toml.find('"') == std::string::npos) return binding_names('"' + toml + '"');
    for (size_t i = 0; i < toml.size(); ++i) {
        const char c = toml[i];
        if (!in) {
            if (c == '"') in = true, cur.clear();
        } else if (c == '\\' && i + 1 < toml.size()) {
            cur += toml[++i];
        } else if (c == '"') {
            in = false;
            for (size_t from = 0; from <= cur.size();) {
                size_t to = cur.find('|', from);
                if (to == std::string::npos) to = cur.size();
                std::string name = cur.substr(from, to - from);
                const size_t a = name.find_first_not_of(' '), b = name.find_last_not_of(' ');
                if (a != std::string::npos) out.push_back(name.substr(a, b - a + 1));
                from = to + 1;
            }
        } else {
            cur += c;
        }
    }
    return out;
}

std::string unquote(std::string s) {
    if (s.size() >= 2 && (s.front() == '"' || s.front() == '\'') && s.back() == s.front()) s = s.substr(1, s.size() - 2);
    return s;
}

// The GL entry points the picture needs: a texture and a blit, no shader. The overlay's backend loads its own.
struct Gl {
    using GenFn = void (*)(int, unsigned*);
    using BindFn = void (*)(unsigned, unsigned);
    using Fn = void (*)();
    GenFn gen_textures = nullptr, gen_framebuffers = nullptr;
    BindFn bind_texture = nullptr, bind_framebuffer = nullptr;
    void (*tex_parameteri)(unsigned, unsigned, int) = nullptr;
    void (*tex_image_2d)(unsigned, int, int, int, int, int, unsigned, unsigned, const void*) = nullptr;
    void (*tex_sub_image_2d)(unsigned, int, int, int, int, int, unsigned, unsigned, const void*) = nullptr;
    void (*framebuffer_texture_2d)(unsigned, unsigned, unsigned, unsigned, int) = nullptr;
    void (*blit_framebuffer)(int, int, int, int, int, int, int, int, unsigned, unsigned) = nullptr;
    void (*clear_color)(float, float, float, float) = nullptr;
    void (*clear)(unsigned) = nullptr;
    void (*disable)(unsigned) = nullptr;
    void (*pixel_storei)(unsigned, int) = nullptr;
    void (*read_pixels)(int, int, int, int, unsigned, unsigned, void*) = nullptr;

    bool load() {
        auto p = [](const char* n) { return reinterpret_cast<void (*)()>(SDL_GL_GetProcAddress(n)); };
#define TOREC_GL(member, name) member = reinterpret_cast<decltype(member)>(p(name))
        TOREC_GL(gen_textures, "glGenTextures");
        TOREC_GL(gen_framebuffers, "glGenFramebuffers");
        TOREC_GL(bind_texture, "glBindTexture");
        TOREC_GL(bind_framebuffer, "glBindFramebuffer");
        TOREC_GL(tex_parameteri, "glTexParameteri");
        TOREC_GL(tex_image_2d, "glTexImage2D");
        TOREC_GL(tex_sub_image_2d, "glTexSubImage2D");
        TOREC_GL(framebuffer_texture_2d, "glFramebufferTexture2D");
        TOREC_GL(blit_framebuffer, "glBlitFramebuffer");
        TOREC_GL(clear_color, "glClearColor");
        TOREC_GL(clear, "glClear");
        TOREC_GL(disable, "glDisable");
        TOREC_GL(pixel_storei, "glPixelStorei");
        TOREC_GL(read_pixels, "glReadPixels");
#undef TOREC_GL
        return gen_textures && gen_framebuffers && bind_texture && bind_framebuffer && tex_parameteri && tex_image_2d && tex_sub_image_2d &&
               framebuffer_texture_2d && blit_framebuffer && clear_color && clear && disable && pixel_storei && read_pixels;
    }
};

constexpr unsigned GL_TEXTURE_2D = 0x0DE1, GL_TEXTURE_MIN_FILTER = 0x2801, GL_TEXTURE_MAG_FILTER = 0x2800, GL_NEAREST = 0x2600, GL_LINEAR = 0x2601;
constexpr unsigned GL_RGBA8 = 0x8058, GL_BGRA = 0x80E1, GL_UNSIGNED_BYTE = 0x1401, GL_READ_FRAMEBUFFER = 0x8CA8, GL_DRAW_FRAMEBUFFER = 0x8CA9;
constexpr unsigned GL_FRAMEBUFFER = 0x8D40, GL_COLOR_ATTACHMENT0 = 0x8CE0, GL_COLOR_BUFFER_BIT = 0x4000, GL_SCISSOR_TEST = 0x0C11, GL_UNPACK_ROW_LENGTH = 0x0CF2;
constexpr unsigned GL_RGBA = 0x1908;

}  // namespace

struct TorecPlayer;

namespace {

class Host;

}  // namespace

struct TorecPlayer {
    SDL_Window* window = nullptr;
    SDL_GLContext context = nullptr;
    Gl gl;
    unsigned texture = 0, fbo = 0;
    int tex_w = 0, tex_h = 0;
    int pic_w = 0, pic_h = 0;
    std::unique_ptr<ov::Overlay> overlay;
    std::unique_ptr<Host> host;

    std::vector<SDL_Gamepad*> pads;
    std::vector<SDL_Scancode> keys[kBindCount];
    std::vector<PadInput> pad_inputs[kBindCount];
    uint32_t caps = 0;
    std::string data_dir;
    int pending_state_op = 0;  // the overlay's Save / Load state, to be handed to the player at the next poll
    int logical_w = 0, logical_h = 0;
    int pending_state_slot = 1;
    std::chrono::steady_clock::time_point reloaded_at = std::chrono::steady_clock::now();
    int ui_french() const;
    int state_slot() const;
    uint64_t generation = 0;

    // The settings in force. `file_*` is what the file said at the last read (a command-line override stays until the file's value changes).
    bool fullscreen = false;
    int scale = 3;
    bool linear = false;
    float volume = 1.0f;
    std::string audio_device;
    SDL_AudioStream* audio = nullptr;
    TorecAudioCallback audio_callback = nullptr;
    void* audio_user = nullptr;
    std::vector<float> audio_buffer;
    uint32_t audio_generation = 0;
    int file_scale = -1, file_fullscreen = -1;
    int window_scale = 0;  // the scale the window size was last set for
    bool quit = false;

    // Frame rate of the pictures shown, for the statistics.
    std::chrono::steady_clock::time_point fps_at = std::chrono::steady_clock::now();
    int fps_frames = 0;
    double fps = 0.0;

    // Test driver (TOREC_PLAYER_DRIVE): see drive().
    struct Step {
        long frame;
        std::string kind, arg;
    };
    std::vector<Step> steps;
    size_t next_step = 0;
    long presented = 0;
    SDL_JoystickID virtual_id = 0;
    SDL_Joystick* virtual_js = nullptr;
    std::string pending_shot;  // written once the overlay is drawn
    std::vector<std::pair<long, int>> releases;  // (frame, SDL_GamepadButton) of the virtual pad

    std::string raw(const char* key) const {
        if (!overlay) return {};
        const auto v = overlay->instance().raw("main", key);
        return v ? *v : std::string();
    }
    bool write(const char* key, const std::string& toml) {
        if (!overlay) return false;
        std::string error;
        return overlay->instance().set_raw("main", key, toml, error);
    }

    void open_pad(SDL_JoystickID id);
    void close_pad(SDL_JoystickID id);
    void load_bindings();
    void apply_settings(bool initial, int scale_override, int fullscreen_override);
    void set_fullscreen(bool on);
    bool create_texture(int w, int h);
    void attach_virtual_pad();
    void drive();
    void shot(const std::string& path);
    uint32_t actions() const;

    int native_w = 0, native_h = 0;
};

namespace {

class Host final : public ov::Host {
public:
    explicit Host(TorecPlayer& p) : p_(p) {}

    bool supports(const std::string& capability) override {
        namespace cap = ov::capability;
        if (capability == cap::speed) return p_.caps & TOREC_CAP_SPEED;
        if (capability == cap::pause) return p_.caps & TOREC_CAP_PAUSE;
        if (capability == cap::states) return p_.caps & TOREC_CAP_STATES;
        if (capability == cap::resolution) return p_.caps & TOREC_CAP_RESOLUTION;
        if (capability == cap::widescreen) return p_.caps & TOREC_CAP_WIDESCREEN;
        if (capability == cap::language) return p_.caps & TOREC_CAP_LANGUAGE;
        return false;
    }
    // The player reads Overlay::paused() at every poll; nothing to do when the menu opens.
    void set_paused(bool) override {}
    // The player is not re-entered from inside the overlay's drawing: the action is handed over at the next poll and its outcome is
    // told with torec_player_notify.
    ov::StateResult save_state(int slot, const std::string&) override { return request(TOREC_STATE_SAVE, slot); }
    ov::StateResult load_state(int slot, const std::string&) override { return request(TOREC_STATE_LOAD, slot); }
    ov::StateSlot state_info(int slot, const std::string& language) override {
        ov::StateSlot out;
        std::error_code ec;
        const std::filesystem::path path = std::filesystem::path(p_.data_dir) / "states" / ("slot" + std::to_string(slot) + ".state");
        const auto ft = std::filesystem::last_write_time(path, ec);
        if (ec) return out;
        const auto sys = std::chrono::system_clock::now() + std::chrono::duration_cast<std::chrono::system_clock::duration>(ft - std::filesystem::file_time_type::clock::now());
        const std::time_t t = std::chrono::system_clock::to_time_t(sys);
        std::tm tm{};
#ifdef _WIN32
        localtime_s(&tm, &t);
#else
        localtime_r(&t, &tm);
#endif
        char text[64];
        std::strftime(text, sizeof text, language == "fr" ? "%d/%m/%Y %H:%M" : "%b %d %Y, %I:%M %p", &tm);
        out.used = true;
        out.when = text;
        return out;
    }

    std::vector<std::string> list(const std::string& name) override {
        std::vector<std::string> out;
        if (name == "audio.devices") {
            int count = 0;
            if (SDL_AudioDeviceID* ids = SDL_GetAudioPlaybackDevices(&count)) {
                for (int i = 0; i < count; ++i)
                    if (const char* n = SDL_GetAudioDeviceName(ids[i])) out.push_back(n);
                SDL_free(ids);
            }
        } else if (name == "gamepads") {
            for (SDL_Gamepad* g : p_.pads)
                if (const char* n = SDL_GetGamepadName(g)) out.push_back(n);
        }
        return out;
    }
    void changed(const ov::Setting&) override { p_.generation = ~0ull; }  // re-read on the next poll

    void begin_capture(bool pad) override {
        capture_ = true;
        capture_pad_ = pad;
        captured_.clear();
    }
    bool capturing() override { return capture_; }
    bool poll_capture(std::string& name) override {
        if (captured_.empty()) return false;
        name = std::move(captured_);
        captured_.clear();
        capture_ = false;
        return true;
    }
    void cancel_capture() override {
        capture_ = false;
        captured_.clear();
    }
    void set_suspended(bool suspended) override { suspended_ = suspended; }
    bool take_toggle_request() override {
        const bool r = toggle_;
        toggle_ = false;
        return r;
    }
    void quit() override { quit_ = true; }

    bool suspended() const { return suspended_; }
    bool quit_requested() const { return quit_; }
    void on_event(const SDL_Event& e) {
        if (e.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN && e.gbutton.button == SDL_GAMEPAD_BUTTON_GUIDE) toggle_ = true;
    }
    // An event the overlay did not take: the answer of a capture, if one is waiting.
    void capture_event(const SDL_Event& e) {
        if (!capture_ || !captured_.empty()) return;
        if (!capture_pad_) {
            if (e.type != SDL_EVENT_KEY_DOWN || e.key.repeat) return;
            const SDL_Scancode sc = e.key.scancode;
            if (sc == SDL_SCANCODE_ESCAPE) {
                cancel_capture();
            } else if (sc != SDL_SCANCODE_F1 && sc != SDL_SCANCODE_F11) {
                const char* name = SDL_GetScancodeName(sc);
                if (name && *name && SDL_GetScancodeFromName(name) == sc) captured_ = name;  // only names that read back to the same key
            }
        } else if (e.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN) {
            if (const char* n = pad_button_name(e.gbutton.button)) captured_ = n;
        } else if (e.type == SDL_EVENT_GAMEPAD_AXIS_MOTION) {
            if (const char* n = pad_axis_name(e.gaxis.axis, e.gaxis.value)) captured_ = n;
        }
    }

private:
    ov::StateResult request(int op, int slot) {
        p_.pending_state_op = op;
        p_.pending_state_slot = slot;
        return {true, {}};
    }
    TorecPlayer& p_;
    bool capture_ = false, capture_pad_ = false, toggle_ = false, quit_ = false, suspended_ = false;
    std::string captured_;
};

void set_error(char* error, size_t size, const std::string& message) {
    if (error && size) std::snprintf(error, size, "%s", message.c_str());
}

}  // namespace

void TorecPlayer::open_pad(SDL_JoystickID id) {
    for (SDL_Gamepad* g : pads)
        if (SDL_GetGamepadID(g) == id) return;
    if (SDL_Gamepad* g = SDL_OpenGamepad(id)) pads.push_back(g);
}

void TorecPlayer::close_pad(SDL_JoystickID id) {
    for (auto it = pads.begin(); it != pads.end(); ++it)
        if (SDL_GetGamepadID(*it) == id) {
            SDL_CloseGamepad(*it);
            pads.erase(it);
            return;
        }
}

// The bindings of [keys] and [pad]: the file, else the manifest's defaults (Instance::raw), else the built-in ones. A name that means
// nothing is skipped (the overlay refuses what the manifest cannot hold; a hand-written file may say anything).
void TorecPlayer::load_bindings() {
    for (int a = 0; a < kBindCount; ++a) {
        keys[a].clear();
        pad_inputs[a].clear();
        std::string k = raw((std::string("keys/") + kActions[a]).c_str());
        std::string d = raw((std::string("pad/") + kActions[a]).c_str());
        const std::vector<std::string> key_names = overlay && !k.empty() ? binding_names(k) : binding_names(std::string("\"") + kDefaultKeys[a] + "\"");
        const std::vector<std::string> pad_names = overlay && !d.empty() ? binding_names(d) : binding_names(std::string("\"") + kDefaultPad[a] + "\"");
        for (const std::string& n : key_names) {
            const SDL_Keycode key = SDL_GetKeyFromName(n.c_str());
            const SDL_Scancode sc = key == SDLK_UNKNOWN ? SDL_GetScancodeFromName(n.c_str()) : SDL_GetScancodeFromKey(key, nullptr);
            if (sc != SDL_SCANCODE_UNKNOWN && sc != SDL_SCANCODE_F1 && sc != SDL_SCANCODE_F11) keys[a].push_back(sc);
            else std::fprintf(stderr, "[player] keys/%s: unknown key \"%s\"\n", kActions[a], n.c_str());
        }
        for (const std::string& n : pad_names) {
            PadInput in;
            if (parse_pad_name(n, in)) pad_inputs[a].push_back(in);
            else std::fprintf(stderr, "[player] pad/%s: unknown input \"%s\"\n", kActions[a], n.c_str());
        }
    }
}

int TorecPlayer::ui_french() const { return unquote(raw("overlay/language")) == "fr"; }

int TorecPlayer::state_slot() const {
    const std::string v = raw("emulation/state_slot");
    return std::clamp(v.empty() ? 1 : std::atoi(v.c_str()), 1, 4);
}

uint32_t TorecPlayer::actions() const {
    uint32_t mask = 0;
    const bool* kb = SDL_GetKeyboardState(nullptr);
    for (int a = 0; a < kBindCount; ++a) {
        bool down = false;
        for (SDL_Scancode sc : keys[a]) down = down || kb[sc];
        for (size_t i = 0; i < pad_inputs[a].size() && !down; ++i) {
            const PadInput& in = pad_inputs[a][i];
            for (SDL_Gamepad* g : pads) {
                if (!in.axis) down = down || SDL_GetGamepadButton(g, SDL_GamepadButton(in.id));
                else {
                    const int v = SDL_GetGamepadAxis(g, SDL_GamepadAxis(in.id));
                    down = down || (in.sign > 0 ? v >= kStick : v <= -kStick);
                }
            }
        }
        if (down) mask |= 1u << a;
    }
    return mask;
}

void TorecPlayer::set_fullscreen(bool on) {
    fullscreen = on;
    SDL_SetWindowFullscreen(window, on);
}

// Reads the settings and brings the window to them. At start the command line wins over the file; afterwards a value the
// file changed wins again, one it did not change keeps what the window has.
void TorecPlayer::apply_settings(bool initial, int scale_override, int fullscreen_override) {
    if (overlay) overlay->instance().reload();
    const std::string r_fs = raw("video/fullscreen"), r_scale = raw("video/scale"), r_filter = raw("video/filter"), r_vol = raw("audio/volume");
    const int fs = r_fs.empty() ? 0 : r_fs == "true" ? 1 : 0;
    const int sc = std::clamp(r_scale.empty() ? 3 : std::atoi(r_scale.c_str()), 1, 6);
    linear = unquote(r_filter) == "linear";
    volume = r_vol.empty() ? 1.0f : std::clamp(float(std::atof(r_vol.c_str())), 0.0f, 1.0f);
    if (initial) {
        scale = scale_override > 0 ? std::clamp(scale_override, 1, 16) : sc;
        set_fullscreen(fullscreen_override >= 0 ? fullscreen_override != 0 : fs != 0);
    } else {
        if (sc != file_scale) scale = sc;
        if (fs != file_fullscreen) set_fullscreen(fs != 0);
    }
    file_scale = sc;
    file_fullscreen = fs;
    if (!fullscreen && window_scale != scale && native_w > 0) {
        SDL_SetWindowSize(window, native_w * scale, native_h * scale);
        window_scale = scale;
    }
    const std::string device = unquote(raw("audio/device"));
    if (device != audio_device) {
        audio_device = device;
        ++audio_generation;
    }
    load_bindings();
    if (overlay) generation = overlay->instance().generation();
}

bool TorecPlayer::create_texture(int w, int h) {
    if (!texture) {
        gl.gen_textures(1, &texture);
        gl.gen_framebuffers(1, &fbo);
    }
    gl.bind_texture(GL_TEXTURE_2D, texture);
    gl.tex_parameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    gl.tex_parameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    gl.pixel_storei(GL_UNPACK_ROW_LENGTH, 0);
    gl.tex_image_2d(GL_TEXTURE_2D, 0, int(GL_RGBA8), w, h, 0, GL_BGRA, GL_UNSIGNED_BYTE, nullptr);
    gl.bind_framebuffer(GL_READ_FRAMEBUFFER, fbo);
    gl.framebuffer_texture_2d(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
    tex_w = w;
    tex_h = h;
    return true;
}

void TorecPlayer::attach_virtual_pad() {
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.button_mask = (1u << SDL_GAMEPAD_BUTTON_COUNT) - 1;  // a standard layout: SDL makes the gamepad mapping itself
    desc.axis_mask = (1u << SDL_GAMEPAD_AXIS_COUNT) - 1;
    desc.name = "torec test pad";
    virtual_id = SDL_AttachVirtualJoystick(&desc);
    virtual_js = virtual_id ? SDL_OpenJoystick(virtual_id) : nullptr;
}

// TOREC_PLAYER_DRIVE="FRAME:key:Down,FRAME:pad:dpad_down,FRAME:shot:/tmp/a.ppm": presses a key (SDL name) or a button of a
// virtual gamepad (SDL's names: a, b, guide, dpad_down, leftshoulder...) and writes the window as a PPM, at the given picture
// of the run. For looking at the overlay on a machine where nobody presses the keys; the same events as a person's.
void TorecPlayer::drive() {
    while (next_step < steps.size() && steps[next_step].frame <= presented) {
        const Step& s = steps[next_step++];
        if (s.kind == "key") {
            SDL_Event down{};
            down.type = SDL_EVENT_KEY_DOWN;
            down.key.key = SDL_GetKeyFromName(s.arg.c_str());
            down.key.scancode = SDL_GetScancodeFromKey(down.key.key, nullptr);
            down.key.windowID = SDL_GetWindowID(window);
            down.key.down = true;
            SDL_PushEvent(&down);
            SDL_Event up = down;
            up.type = SDL_EVENT_KEY_UP;
            up.key.down = false;
            SDL_PushEvent(&up);
        } else if (s.kind == "pad") {
            const SDL_GamepadButton b = SDL_GetGamepadButtonFromString(s.arg.c_str());
            if (virtual_js && b != SDL_GAMEPAD_BUTTON_INVALID) {
                SDL_SetJoystickVirtualButton(virtual_js, int(b), true);
                releases.push_back({presented + 4, int(b)});
            }
        } else if (s.kind == "shot") {
            pending_shot = s.arg;
        }
    }
    for (auto it = releases.begin(); it != releases.end();) {
        if (it->first <= presented && virtual_js) {
            SDL_SetJoystickVirtualButton(virtual_js, it->second, false);
            it = releases.erase(it);
        } else {
            ++it;
        }
    }
}

void TorecPlayer::shot(const std::string& path) {
    int w = 0, h = 0;
    SDL_GetWindowSizeInPixels(window, &w, &h);
    std::vector<unsigned char> rgba(size_t(w) * size_t(h) * 4);
    gl.bind_framebuffer(GL_READ_FRAMEBUFFER, 0);
    gl.read_pixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, rgba.data());
    if (FILE* f = std::fopen(path.c_str(), "wb")) {
        std::fprintf(f, "P6\n%d %d\n255\n", w, h);
        for (int y = h - 1; y >= 0; --y)
            for (int x = 0; x < w; ++x) std::fwrite(&rgba[(size_t(y) * size_t(w) + size_t(x)) * 4], 1, 3, f);
        std::fclose(f);
    }
}

extern "C" {

uint32_t torec_player_abi(void) { return TOREC_PLAYER_ABI; }

TorecPlayer* torec_player_open(const TorecPlayerConfig* config, char* error, size_t error_size) {
    if (!config || config->abi != TOREC_PLAYER_ABI || config->width <= 0 || config->height <= 0) {
        set_error(error, error_size, "torec_player: wrong version of the interface");
        return nullptr;
    }
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD)) {
        set_error(error, error_size, std::string("SDL: ") + SDL_GetError());
        return nullptr;
    }
    auto p = std::make_unique<TorecPlayer>();
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
    SDL_GL_SetAttribute(SDL_GL_ALPHA_SIZE, 0);
    if (!SDL_InitSubSystem(SDL_INIT_AUDIO)) std::fprintf(stderr, "[player] no sound: %s\n", SDL_GetError());
    p->native_w = p->logical_w = config->width;
    p->native_h = p->logical_h = config->height;
    // Hidden until the settings are known, so that the window opens once, at its size and mode.
    p->window = SDL_CreateWindow(config->title ? config->title : "player", config->width * 3, config->height * 3,
                                 SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_HIDDEN);
    p->context = p->window ? SDL_GL_CreateContext(p->window) : nullptr;
    if (!p->context) {
        set_error(error, error_size, std::string("cannot open a window with an OpenGL 3.3 context: ") + SDL_GetError());
        if (p->window) SDL_DestroyWindow(p->window);
        SDL_Quit();
        return nullptr;
    }
    SDL_GL_MakeCurrent(p->window, p->context);
    SDL_GL_SetSwapInterval(0);  // the player paces its frames itself
    if (!p->gl.load()) {
        set_error(error, error_size, "OpenGL 3.3 is missing functions the player needs");
        SDL_GL_DestroyContext(p->context);
        SDL_DestroyWindow(p->window);
        SDL_Quit();
        return nullptr;
    }
    {
        int count = 0;
        if (SDL_JoystickID* ids = SDL_GetGamepads(&count)) {
            for (int i = 0; i < count; ++i) p->open_pad(ids[i]);
            SDL_free(ids);
        }
    }
    p->caps = config->caps;
    p->data_dir = config->data_dir ? config->data_dir : "";
    if (p->data_dir.empty()) p->caps &= ~uint32_t(TOREC_CAP_STATES);
    p->host = std::make_unique<Host>(*p);
    const char* manifest = config->manifest && *config->manifest ? config->manifest : nullptr;
    if (manifest) {
        ov::Options options;
        options.manifest_path = manifest;
        options.paths.data = config->data_dir ? config->data_dir : "";
        options.paths.install = std::filesystem::path(manifest).parent_path().string();
        const char* home = std::getenv("HOME");
        if (!home) home = std::getenv("USERPROFILE");
        options.paths.home = home ? home : "";
        options.host = p->host.get();
        std::string why;
        p->overlay = ov::Overlay::create(p->window, options, why);
        if (!p->overlay) std::fprintf(stderr, "[player] %s: the settings overlay is off\n", why.c_str());
    } else {
        std::fprintf(stderr, "[player] no manifest: the settings overlay is off\n");
    }
    p->apply_settings(true, config->scale, config->fullscreen);
    if (const char* drive = std::getenv("TOREC_PLAYER_DRIVE")) {
        const std::string spec = drive;
        for (size_t from = 0; from < spec.size();) {
            size_t to = spec.find(',', from);
            if (to == std::string::npos) to = spec.size();
            const std::string item = spec.substr(from, to - from);
            const size_t a = item.find(':'), b = a == std::string::npos ? a : item.find(':', a + 1);
            if (b != std::string::npos) p->steps.push_back({std::atol(item.substr(0, a).c_str()), item.substr(a + 1, b - a - 1), item.substr(b + 1)});
            from = to + 1;
        }
    }
    if (std::any_of(p->steps.begin(), p->steps.end(), [](const TorecPlayer::Step& s) { return s.kind == "pad"; })) p->attach_virtual_pad();
    SDL_SetWindowPosition(p->window, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED);
    SDL_ShowWindow(p->window);
    return p.release();
}

void torec_player_close(TorecPlayer* p) {
    if (!p) return;
    if (p->audio) SDL_DestroyAudioStream(p->audio);  // before the callback's owner goes
    p->overlay.reset();  // before the context it draws with
    p->host.reset();
    for (SDL_Gamepad* g : p->pads) SDL_CloseGamepad(g);
    if (p->virtual_js) SDL_CloseJoystick(p->virtual_js);
    SDL_GL_DestroyContext(p->context);
    SDL_DestroyWindow(p->window);
    delete p;
    SDL_Quit();
}

void torec_player_poll(TorecPlayer* p, TorecPoll* out) {
    SDL_Event e;
    while (SDL_PollEvent(&e)) {
        if (e.type == SDL_EVENT_QUIT || e.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED) p->quit = true;
        if (e.type == SDL_EVENT_GAMEPAD_ADDED) p->open_pad(e.gdevice.which);
        if (e.type == SDL_EVENT_GAMEPAD_REMOVED) p->close_pad(e.gdevice.which);
        p->host->on_event(e);
        if (p->overlay && p->overlay->process_event(e)) continue;
        p->host->capture_event(e);
        // The state controls act once per press, on the press event (not on the keyboard state, which an event-less release can bounce).
        if (!p->overlay || !p->overlay->visible()) {
            for (int bind : {kStateSave, kStateLoad}) {
                bool hit = false;
                if (e.type == SDL_EVENT_KEY_DOWN && !e.key.repeat) hit = std::find(p->keys[bind].begin(), p->keys[bind].end(), e.key.scancode) != p->keys[bind].end();
                if (e.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN)
                    for (const PadInput& in : p->pad_inputs[bind]) hit = hit || (!in.axis && in.id == e.gbutton.button);
                if (hit && !p->pending_state_op) {
                    p->pending_state_op = bind == kStateSave ? TOREC_STATE_SAVE : TOREC_STATE_LOAD;
                    p->pending_state_slot = p->state_slot();
                }
            }
        }
        if (e.type == SDL_EVENT_KEY_DOWN && !e.key.repeat) {
            const bool alt = (SDL_GetModState() & SDL_KMOD_ALT) != 0;
            if (e.key.scancode == SDL_SCANCODE_F11 || (alt && (e.key.scancode == SDL_SCANCODE_RETURN || e.key.scancode == SDL_SCANCODE_KP_ENTER))) {
                // Written to the file like the overlay's switch, so that the two never disagree.
                if (!p->write("video/fullscreen", p->fullscreen ? "false" : "true")) p->set_fullscreen(!p->fullscreen);
                p->generation = ~0ull;
            }
        }
    }
    // The launcher or the player's user may edit settings.toml while the game runs: read it again once a second.
    if (p->overlay && std::chrono::steady_clock::now() - p->reloaded_at >= std::chrono::seconds(1)) {
        p->reloaded_at = std::chrono::steady_clock::now();
        p->overlay->instance().reload();
    }
    if (p->overlay && p->overlay->instance().generation() != p->generation) p->apply_settings(false, 0, -1);
    if (p->overlay && p->overlay->quit_requested()) p->quit = true;
    const bool open = p->overlay && p->overlay->visible();
    out->overlay = open;
    out->quit = p->quit || p->host->quit_requested();
    out->volume = p->volume;
    out->audio_generation = p->audio_generation;
    const uint32_t binds = open || p->host->suspended() ? 0 : p->actions();
    out->actions = binds & ((1u << kActionCount) - 1);
    out->fast = (p->caps & TOREC_CAP_SPEED) && (binds >> kFastForward & 1);
    out->paused = (p->caps & TOREC_CAP_PAUSE) && p->overlay && p->overlay->paused();
    const std::string speed = p->raw("emulation/speed");
    const int sp = speed.empty() ? 1 : std::atoi(speed.c_str());
    out->speed = (p->caps & TOREC_CAP_SPEED) ? (sp == 2 || sp == 4 ? sp : 1) : 1;
    const std::string res = p->raw("video/resolution");
    out->resolution = (p->caps & TOREC_CAP_RESOLUTION) ? std::clamp(res.empty() ? 1 : std::atoi(res.c_str()), 1, 4) : 1;
    out->wide = (p->caps & TOREC_CAP_WIDESCREEN) && unquote(p->raw("video/aspect")) == "wide";
    out->state_slot = p->state_slot();
    out->state_op = TOREC_STATE_NONE;
    if (p->caps & TOREC_CAP_STATES) {
        if (p->pending_state_op) {
            out->state_op = p->pending_state_op;
            out->state_slot = p->pending_state_slot;
        }
    }
    p->pending_state_op = 0;
    out->ui_french = p->ui_french();
    std::memset(out->language, 0, sizeof out->language);
    if (p->caps & TOREC_CAP_LANGUAGE) std::snprintf(out->language, sizeof out->language, "%s", unquote(p->raw("game/language")).c_str());
}

void torec_player_notify(TorecPlayer* p, const char* message, int32_t error) {
    if (!message || !*message) return;
    std::fprintf(stderr, "[player] %s%s\n", error ? "error: " : "", message);
    if (p->overlay) p->overlay->notify(message, error != 0);
}

void torec_player_present(TorecPlayer* p, const uint32_t* pixels, int32_t w, int32_t h, int32_t logical_w, int32_t logical_h) {
    if (w <= 0 || h <= 0 || !pixels) return;
    if (logical_w <= 0 || logical_h <= 0) logical_w = w, logical_h = h;
    if (logical_w != p->logical_w || logical_h != p->logical_h) {
        // The picture's shape changed (the wide aspect was switched): the window follows, as when the scale changes.
        p->logical_w = p->native_w = logical_w;
        p->logical_h = p->native_h = logical_h;
        if (!p->fullscreen) SDL_SetWindowSize(p->window, logical_w * p->scale, logical_h * p->scale);
    }
    p->drive();
    const Gl& gl = p->gl;
    if (w != p->tex_w || h != p->tex_h) p->create_texture(w, h);
    gl.bind_texture(GL_TEXTURE_2D, p->texture);
    gl.pixel_storei(GL_UNPACK_ROW_LENGTH, 0);
    gl.tex_sub_image_2d(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    int ww = 0, wh = 0;
    SDL_GetWindowSizeInPixels(p->window, &ww, &wh);
    gl.disable(GL_SCISSOR_TEST);
    gl.bind_framebuffer(GL_DRAW_FRAMEBUFFER, 0);
    gl.clear_color(0.f, 0.f, 0.f, 1.f);
    gl.clear(GL_COLOR_BUFFER_BIT);
    // Nearest: the largest whole multiple that fits (the pixels stay square and sharp); linear: the largest size of the same shape.
    int dw, dh;
    if (!p->linear) {
        const int k = std::max(1, std::min(ww / logical_w, wh / logical_h));
        dw = logical_w * k;
        dh = logical_h * k;
    } else {
        const double k = std::min(double(ww) / logical_w, double(wh) / logical_h);
        dw = std::max(1, int(logical_w * k));
        dh = std::max(1, int(logical_h * k));
    }
    const int x0 = (ww - dw) / 2, y0 = (wh - dh) / 2;
    gl.bind_framebuffer(GL_READ_FRAMEBUFFER, p->fbo);
    gl.blit_framebuffer(0, h, w, 0, x0, y0, x0 + dw, y0 + dh, GL_COLOR_BUFFER_BIT, p->linear ? GL_LINEAR : GL_NEAREST);
    gl.bind_framebuffer(GL_FRAMEBUFFER, 0);

    // The rate of the pictures shown, twice a second.
    ++p->fps_frames;
    const auto now = std::chrono::steady_clock::now();
    const double dt = std::chrono::duration<double>(now - p->fps_at).count();
    if (dt >= 0.5) {
        p->fps = p->fps_frames / dt;
        p->fps_frames = 0;
        p->fps_at = now;
    }
    if (p->overlay) p->overlay->draw(ww, wh, p->fps);
    if (!p->pending_shot.empty()) {
        p->shot(p->pending_shot);
        p->pending_shot.clear();
    }
    ++p->presented;
    SDL_GL_SwapWindow(p->window);
}

}  // extern "C"

namespace {

// SDL asks for `additional_amount` bytes: the player's callback makes them.
void SDLCALL audio_pull(void* userdata, SDL_AudioStream* stream, int additional_amount, int /*total_amount*/) {
    TorecPlayer* p = static_cast<TorecPlayer*>(userdata);
    const int frames = additional_amount / int(2 * sizeof(float));
    if (frames <= 0 || !p->audio_callback) return;
    p->audio_buffer.resize(size_t(frames) * 2);
    p->audio_callback(p->audio_user, p->audio_buffer.data(), frames);
    SDL_PutAudioStreamData(stream, p->audio_buffer.data(), frames * int(2 * sizeof(float)));
}

}  // namespace

extern "C" {

int32_t torec_player_audio_open(TorecPlayer* p) {
    if (p->audio) {
        SDL_DestroyAudioStream(p->audio);  // waits for a callback in progress
        p->audio = nullptr;
    }
    p->audio_callback = nullptr;
    SDL_AudioDeviceID device = SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK;
    if (!p->audio_device.empty()) {
        int count = 0;
        if (SDL_AudioDeviceID* ids = SDL_GetAudioPlaybackDevices(&count)) {
            for (int i = 0; i < count; ++i) {
                const char* name = SDL_GetAudioDeviceName(ids[i]);
                if (name && p->audio_device == name) device = ids[i];
            }
            SDL_free(ids);
        }
        if (device == SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK) std::fprintf(stderr, "[player] audio: output \"%s\" not found, using the default\n", p->audio_device.c_str());
    }
    SDL_AudioSpec spec{};
    int frames = 0;
    if (!SDL_GetAudioDeviceFormat(device, &spec, &frames) || spec.freq <= 0) {
        std::fprintf(stderr, "[player] no sound output: %s\n", SDL_GetError());
        return 0;
    }
    spec.format = SDL_AUDIO_F32;
    spec.channels = 2;
    p->audio = SDL_OpenAudioDeviceStream(device, &spec, nullptr, nullptr);  // paused
    if (!p->audio) {
        std::fprintf(stderr, "[player] no sound output: %s\n", SDL_GetError());
        return 0;
    }
    std::fprintf(stderr, "audio: %s @ %d Hz, 2 ch, F32 (SDL)\n", p->audio_device.empty() ? "default" : p->audio_device.c_str(), spec.freq);
    return spec.freq;
}

void torec_player_audio_start(TorecPlayer* p, TorecAudioCallback callback, void* user) {
    if (!p->audio) return;
    p->audio_callback = callback;
    p->audio_user = user;
    SDL_SetAudioStreamGetCallback(p->audio, audio_pull, p);
    SDL_ResumeAudioStreamDevice(p->audio);
}

}  // extern "C"
