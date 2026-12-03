"""Generate temporary hardware declarations for portable integration tests."""
from pathlib import Path
import sys
p=Path(sys.argv[1]);p.mkdir(exist_ok=True)
files={
'xil_types.h':'#include <stdint.h>\ntypedef uint8_t u8;typedef uint16_t u16;typedef uint32_t u32;\n',
'xil_util.h':'#include <stdint.h>\n#define INLINE inline\n#define XIL_BUILD_VERSION(a,b) ((a)*100U+(b))\n',
'xil_io.h':'#include <stdint.h>\n',
'xil_printf.h':'int xil_printf(const char *,...);\n',
'xiltimer.h':'#include <stdint.h>\ntypedef uint64_t XTime;\n#define COUNTS_PER_SECOND 1000U\nvoid XTime_GetTime(XTime *);\n',
'xparameters.h':'/* Host filesystem fixture: no MMIO. */\n',
'xstatus.h':'#define XST_SUCCESS 0\n#define XST_FAILURE 1\n',
'xil_cache.h':'#include <stdint.h>\ntypedef intptr_t INTPTR;\nstatic inline void Xil_DCacheFlushRange(INTPTR a,unsigned n){(void)a;(void)n;}\n',
}
for name,text in files.items():(p/name).write_text(text,encoding='ascii')
