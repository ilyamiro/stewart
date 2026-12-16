cmake_minimum_required(VERSION 3.21)
project(stewart-desktop LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(FONT_FILES "" CACHE STRING "Font files installed with the app and loaded at startup")

find_package(Qt6 6.9 REQUIRED COMPONENTS Network Quick QuickControls2 ShaderTools Test Widgets)
qt_standard_project_setup(REQUIRES 6.9)

set_source_files_properties(qml/Theme.qml PROPERTIES QT_QML_SINGLETON_TYPE TRUE)

qt_add_executable(stewart-desktop src/main.cpp)
qt_add_qml_module(stewart-desktop
    URI Stewart
    SOURCES
        src/blocks.cpp src/blocks.h
        src/client.cpp src/client.h
        src/messages.cpp src/messages.h
        src/prose.cpp src/prose.h
        src/tray.cpp src/tray.h
        src/visicanvas.cpp src/visicanvas.h
    QML_FILES
        qml/Main.qml
        qml/Blocks.qml
        qml/ButtonSurface.qml
        qml/Choice.qml
        qml/CodeBlock.qml
        qml/CommandList.qml
        qml/Composer.qml
        qml/Conversation.qml
        qml/EffortMenu.qml
        qml/Entry.qml
        qml/Fade.qml
        qml/FigurePicker.qml
        qml/FilledButton.qml
        qml/Icon.qml
        qml/IconButton.qml
        qml/Launcher.qml
        qml/MenuOption.qml
        qml/ModelPicker.qml
        qml/NumberBox.qml
        qml/PickerButton.qml
        qml/PluginCard.qml
        qml/Preview.qml
        qml/PopupMenu.qml
        qml/Scroll.qml
        qml/SettingGroup.qml
        qml/SettingRow.qml
        qml/SettingRows.qml
        qml/Settings.qml
        qml/Sidebar.qml
        qml/StringList.qml
        qml/Theme.qml
        qml/Tip.qml
        qml/Toggle.qml
        qml/ToolCard.qml
        qml/Visi.qml
        qml/visi.mjs
        qml/Voice.qml
    RESOURCES stewart.png
)
qt_add_shaders(stewart-desktop shaders
    BATCHABLE
    PREFIX /qt/qml/Stewart/qml
    FILES shaders/glow.frag shaders/orb.frag shaders/visi.frag shaders/visi.vert shaders/voice.frag
)
target_include_directories(stewart-desktop PRIVATE src)
target_link_libraries(stewart-desktop PRIVATE Qt6::Network Qt6::Quick Qt6::QuickControls2 Qt6::Widgets)

include(GNUInstallDirs)
set(FONT_DIR ${CMAKE_INSTALL_FULL_DATADIR}/stewart-desktop/fonts)
target_compile_definitions(stewart-desktop PRIVATE FONT_DIR="${FONT_DIR}")

install(TARGETS stewart-desktop)
install(FILES ${FONT_FILES} DESTINATION ${FONT_DIR})
install(FILES stewart-desktop.desktop DESTINATION ${CMAKE_INSTALL_DATADIR}/applications)
install(FILES stewart.png DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/256x256/apps RENAME stewart-desktop.png)

enable_testing()
qt_add_executable(blocks-test tests/blocks_test.cpp src/blocks.cpp)
target_include_directories(blocks-test PRIVATE src)
target_link_libraries(blocks-test PRIVATE Qt6::Test)
add_test(NAME blocks COMMAND blocks-test)
qt_add_executable(client-test tests/client_test.cpp src/client.cpp src/client.h src/messages.cpp src/messages.h
    src/blocks.cpp src/blocks.h)
target_include_directories(client-test PRIVATE src)
target_link_libraries(client-test PRIVATE Qt6::Network Qt6::Quick Qt6::Test)
add_test(NAME client COMMAND client-test)
