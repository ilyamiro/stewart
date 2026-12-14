import QtQuick

// Laid over the top edge of something that scrolls, so that it goes out of sight softly; turned around for the bottom.
Rectangle {
    width: parent.width - 12 // not over the scroll bar
    height: 24
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.background }
        GradientStop { position: 1; color: Qt.alpha(Theme.background, 0) }
    }
}
