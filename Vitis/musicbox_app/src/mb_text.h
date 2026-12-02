#ifndef MUSICBOX_TEXT_H
#define MUSICBOX_TEXT_H
#include <stdarg.h>
#include <stddef.h>

/* Display and protocol messages require only ASCII integers and bounded
 * strings. Keep this path independent of newlib's FILE, heap and locale. */
static inline void mb_format(char *out,size_t cap,const char *fmt,...)
    __attribute__((format(printf,3,4)));
static inline void mb_format(char *out,size_t cap,const char *fmt,...)
{
    if(!cap)return;
    char *end=out+cap-1;
    va_list args;
    va_start(args,fmt);
    while(*fmt && out<end){
        if(*fmt!='%'){*out++=*fmt++;continue;}
        ++fmt;
        char pad=*fmt=='0'?'0':' ';
        unsigned width=0;
        while(*fmt>='0' && *fmt<='9')width=width*10U+(unsigned)(*fmt++-'0');
        size_t limit=(size_t)-1;
        if(*fmt=='.'){
            ++fmt;limit=0;
            while(*fmt>='0' && *fmt<='9')limit=limit*10U+(unsigned)(*fmt++-'0');
        }
        char type=*fmt++;
        if(type=='s'){
            const char *s=va_arg(args,const char *);
            while(limit && *s && out<end){*out++=*s++;--limit;}
            continue;
        }
        if(type=='%'){*out++='%';continue;}
        unsigned base=type=='X'?16U:10U,value;
        int negative=0;
        if(type=='d'){int v=va_arg(args,int);negative=v<0;value=negative?0U-(unsigned)v:(unsigned)v;}
        else value=va_arg(args,unsigned);
        char digits[16];unsigned used=0;
        do{digits[used++]="0123456789ABCDEF"[value%base];value/=base;}while(value);
        unsigned len=used+(unsigned)negative;
        if(negative && pad=='0' && out<end)*out++='-';
        while(width>len && out<end){*out++=pad;--width;}
        if(negative && pad!='0' && out<end)*out++='-';
        while(used && out<end)*out++=digits[--used];
    }
    va_end(args);*out=0;
}
#endif
