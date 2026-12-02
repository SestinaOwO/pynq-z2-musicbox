#include "high_scores.h"
#include "rhythm.h"
#include "ff.h"
#include <string.h>
#define RECORDS 256U
#define MAGIC 0x31334752U
struct entry {uint32_t hash,score;};
static struct entry entries[RECORDS];
static unsigned used;
static uint32_t get32(const uint8_t *p){return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;}
static void put32(uint8_t *p,uint32_t v){for(unsigned i=0;i<4;++i)p[i]=(uint8_t)(v>>(i*8));}
static void remember(uint32_t hash,unsigned score){
    for(unsigned i=0;i<used;++i)if(entries[i].hash==hash){if(score>entries[i].score)entries[i].score=score;return;}
    if(used<RECORDS){entries[used].hash=hash;entries[used++].score=score;}
}
void high_scores_load(void){
    memset(entries,0,sizeof(entries));used=0;FIL f;UINT got;uint8_t data[28];
    if(f_open(&f,"0:/RG13.DAT",FA_READ)!=FR_OK)return;
    /* Bounded scan, incomplete/corrupt records are ignored. An interrupted
     * append cannot overwrite earlier records. Revision separates charts. */
    for(unsigned n=0;n<65536U;++n){
        if(f_read(&f,data,sizeof(data),&got)!=FR_OK || got!=sizeof(data))break;
        if(get32(data)==MAGIC && get32(data+4)==RHYTHM_REVISION &&
           get32(data+12)<=1000000U && get32(data+24)==rhythm_fingerprint(data,24))
            remember(get32(data+8),get32(data+12));
    }
    (void)f_close(&f);
}
unsigned high_scores_get(uint32_t hash){for(unsigned i=0;i<used;++i)if(entries[i].hash==hash)return entries[i].score;return 0;}
int high_scores_save(uint32_t hash,unsigned score,unsigned combo){
    if(score>1000000U)return -1;
    if(score<=high_scores_get(hash))return 0;
    FIL f;UINT written;uint8_t data[28]={0};
    put32(data,MAGIC);put32(data+4,RHYTHM_REVISION);put32(data+8,hash);
    put32(data+12,score);put32(data+16,combo);put32(data+24,rhythm_fingerprint(data,24));
    if(f_open(&f,"0:/RG13.DAT",FA_WRITE|FA_OPEN_ALWAYS)!=FR_OK){remember(hash,score);return -1;}
    /* Truncate only the unfinished tail, never a previously complete record. */
    FRESULT rc=f_lseek(&f,f_size(&f)/sizeof(data)*sizeof(data));
    if(rc==FR_OK)rc=f_write(&f,data,sizeof(data),&written);
    int ok=rc==FR_OK && written==sizeof(data);
    if(f_close(&f)!=FR_OK)ok=0;
    remember(hash,score);return ok?0:-1;
}
