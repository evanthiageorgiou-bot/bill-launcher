cmake_minimum_required(VERSION 3.9.4)
project(launcher Java)
find_package(Java 1.7 REQUIRED COMPONENTS Development)

include(UseJava)
set(CMAKE_JAVA_JAR_ENTRY_POINT org.prismlauncher.EntryPoint)
set(CMAKE_JAVA_COMPILE_FLAGS -target 7 -source 7)

set(SRC
    org/billlauncher/EntryPoint.java
    org/billlauncher/launcher/Launcher.java
    org/billlauncher/launcher/impl/AbstractLauncher.java
    org/billlauncher/launcher/impl/StandardLauncher.java
    org/billlauncher/launcher/impl/legacy/LegacyLauncher.java
    org/billlauncher/launcher/impl/legacy/LegacyFrame.java
    org/billlauncher/exception/ParameterNotFoundException.java
    org/billlauncher/exception/ParseException.java
    org/billlauncher/utils/Parameters.java
    org/billlauncher/utils/ReflectionUtils.java
    org/billlauncher/utils/logging/Level.java
    org/billlauncher/utils/logging/Log.java
    net/minecraft/Launcher.java
)
add_jar(NewLaunch ${SRC})
install_jar(NewLaunch "${JARS_DEST_DIR}")
