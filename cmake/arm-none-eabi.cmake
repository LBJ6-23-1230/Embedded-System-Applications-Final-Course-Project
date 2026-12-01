set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES STM32_ARM_GCC)
if(NOT STM32_ARM_GCC)
    find_program(STM32_ARM_GCC NAMES arm-none-eabi-gcc
        HINTS "D:/tool_app/ARM_GNU_Toolchain/bin" REQUIRED)
endif()
set(CMAKE_C_COMPILER "${STM32_ARM_GCC}")

set(CMAKE_C_FLAGS_INIT
    "-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -ffreestanding -ffunction-sections -fdata-sections")
