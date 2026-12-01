cmake_minimum_required(VERSION 3.20)
project(environment_monitor C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_library(freertos_config INTERFACE)
target_include_directories(freertos_config INTERFACE config)

set(FREERTOS_PORT GCC_ARM_CM4F CACHE STRING "FreeRTOS port")
set(FREERTOS_HEAP 4 CACHE STRING "FreeRTOS heap implementation")
add_subdirectory(third_party/FreeRTOS-Kernel)

add_executable(environment_monitor.elf src/main.c src/board.c src/startup.c src/matrix.c src/analysis.c)
target_compile_options(environment_monitor.elf PRIVATE -Wall -Wextra -Werror)
target_link_libraries(environment_monitor.elf PRIVATE freertos_kernel)

set(linker_script "${CMAKE_CURRENT_SOURCE_DIR}/linker/stm32l475.ld")
set_property(TARGET environment_monitor.elf APPEND PROPERTY LINK_DEPENDS "${linker_script}")
target_link_options(environment_monitor.elf PRIVATE
    -nostartfiles --specs=nosys.specs
    "LINKER:--gc-sections,-Map,environment_monitor.map"
    "LINKER:-T,${linker_script}"
)
