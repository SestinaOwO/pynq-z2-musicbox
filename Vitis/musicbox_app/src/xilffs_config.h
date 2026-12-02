#ifndef MUSICBOX_XILFFS_CONFIG_H
#define MUSICBOX_XILFFS_CONFIG_H
/* Application-local FAT16/32. Only the score journal is written by the game;
 * MIDI files and the boot image are never modified. No formatting enabled. */
#define FILE_SYSTEM_INTERFACE_SD
#define FILE_SYSTEM_NUM_LOGIC_VOL 1
#define FILE_SYSTEM_USE_LFN 0
#define FILE_SYSTEM_SET_FS_RPATH 0
#define FILE_SYSTEM_USE_STRFUNC 0
#endif
