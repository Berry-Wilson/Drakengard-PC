#include "GamepadReader.h"

#include <GLFW/glfw3.h>

#include <algorithm>
#include <cctype>
#include <cstdlib>

namespace
{
    // GLFW's GUIDs follow SDL's: XInput pads start with "xinput" in hex, and USB and Bluetooth ones
    // (bus 03 or 05) carry the USB vendor id, little-endian, in their third and fourth bytes.
    ControllerFamily familyFromGuid(const char *guid)
    {
        if (!guid)
            return ControllerFamily::Unknown;
        const std::string g(guid);
        if (g.rfind("78696e707574", 0) == 0)
            return ControllerFamily::Xbox;
        if (g.size() < 12 || (g.rfind("03000000", 0) != 0 && g.rfind("05000000", 0) != 0))
            return ControllerFamily::Unknown;
        const std::string vendorHex = g.substr(10, 2) + g.substr(8, 2);
        switch (std::strtol(vendorHex.c_str(), nullptr, 16))
        {
        case 0x045e: return ControllerFamily::Xbox;        // Microsoft
        case 0x054c: return ControllerFamily::PlayStation; // Sony
        case 0x057e: return ControllerFamily::Nintendo;
        default: return ControllerFamily::Unknown;
        }
    }

    // For controllers made by others, such as an 8BitDo pad in one of its modes, the mapping's name.
    ControllerFamily familyFromName(std::string name)
    {
        std::transform(name.begin(), name.end(), name.begin(), [](unsigned char c) { return char(std::tolower(c)); });
        const auto has = [&](const char *word) { return name.find(word) != std::string::npos; };
        if (has("xbox") || has("xinput"))
            return ControllerFamily::Xbox;
        if (has("playstation") || has("dualshock") || has("dualsense") || has("ps3") || has("ps4") || has("ps5"))
            return ControllerFamily::PlayStation;
        if (has("nintendo") || has("switch") || has("joy-con"))
            return ControllerFamily::Nintendo;
        return ControllerFamily::Unknown;
    }
}

GamepadReader::GamepadReader()
{
    m_ready = glfwInit() == GLFW_TRUE;
}

GamepadReader::~GamepadReader()
{
    if (m_ready)
        glfwTerminate();
}

void GamepadReader::rescan()
{
    if (m_ready)
        glfwTerminate();
    m_ready = glfwInit() == GLFW_TRUE;
}

std::vector<std::string> GamepadReader::names() const
{
    std::vector<std::string> out;
    for (const ControllerInfo &pad : controllers())
        out.push_back(pad.name);
    return out;
}

std::vector<ControllerInfo> GamepadReader::controllers() const
{
    std::vector<ControllerInfo> out;
    if (!m_ready)
        return out;
    for (int jid = GLFW_JOYSTICK_1; jid <= GLFW_JOYSTICK_LAST; ++jid)
    {
        if (!glfwJoystickIsGamepad(jid))
            continue;
        ControllerInfo pad;
        const char *name = glfwGetGamepadName(jid);
        pad.name = name ? name : "Controller";
        pad.family = familyFromGuid(glfwGetJoystickGUID(jid));
        if (pad.family == ControllerFamily::Unknown)
            pad.family = familyFromName(pad.name);
        out.push_back(std::move(pad));
    }
    return out;
}

std::vector<ps2x::input::GamepadState> GamepadReader::read() const
{
    std::vector<ps2x::input::GamepadState> out;
    if (!m_ready)
        return out;
    for (int jid = GLFW_JOYSTICK_1; jid <= GLFW_JOYSTICK_LAST; ++jid)
    {
        GLFWgamepadstate state;
        if (!glfwJoystickIsGamepad(jid) || !glfwGetGamepadState(jid, &state))
            continue;
        ps2x::input::GamepadState pad;
        // ps2x::input numbers buttons and axes in GLFW's order.
        for (int b = 0; b < ps2x::input::kGamepadButtonCount; ++b)
            pad.buttons[b] = state.buttons[b] == GLFW_PRESS;
        for (int a = 0; a < ps2x::input::kGamepadAxisCount; ++a)
            pad.axes[a] = state.axes[a];
        out.push_back(pad);
    }
    return out;
}
