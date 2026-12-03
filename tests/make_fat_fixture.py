"""Disposable FAT16 integration fixture, no access to physical drives."""
from pathlib import Path
import struct,sys
root=Path(__file__).resolve().parents[1]
out=Path(sys.argv[1])
sectors=32768;fat_sectors=128;root_sectors=32;data_start=1+fat_sectors*2+root_sectors
image=bytearray(sectors*512)
boot=memoryview(image)[:512]
boot[:11]=b'\xeb\x3c\x90MSDOS5.0';struct.pack_into('<HBHBHHBHHHII',boot,11,512,1,1,2,512,sectors,0xf8,fat_sectors,63,255,0,0)
boot[36:39]=b'\x80\x00\x29';boot[43:54]=b'MUSICBOX   ';boot[54:62]=b'FAT16   ';boot[510:512]=b'\x55\xaa'
fat=bytearray(fat_sectors*512);struct.pack_into('<HH',fat,0,0xfff8,0xffff)
def entry(name,attr,cluster,size):
    a=bytearray(32);a[:11]=name;a[11]=attr;struct.pack_into('<H',a,26,cluster);struct.pack_into('<I',a,28,size);return a
def cluster_offset(n):return (data_start+n-2)*512
struct.pack_into('<H',fat,4,0xffff)
root_start=(1+fat_sectors*2)*512
image[root_start:root_start+32]=entry(b'MUSIC      ',16,2,0)
directory=cluster_offset(2);next_cluster=3
for index,name in enumerate(['LIST.TXT','ARPEGGIO.MID','CHORDS.MID','SUSTAIN.MID','TEMPO.MID','FUTURE.MID']):
    data=(root/'build/fixtures'/('ARPEGGIO.MID' if name=='FUTURE.MID' else name)).read_bytes()
    if name=='FUTURE.MID':data=data.replace(b'\x90\x3c',b'\x90\x3d',1)+b'UNSEEN TRACK'
    count=(len(data)+511)//512;first=next_cluster
    for j in range(count):
        n=next_cluster;next_cluster+=1;struct.pack_into('<H',fat,n*2,n+1 if j<count-1 else 0xffff)
        offset=cluster_offset(n);chunk=data[j*512:(j+1)*512];image[offset:offset+len(chunk)]=chunk
    base,ext=name.split('.');key=(base.ljust(8)+ext.ljust(3)).encode('ascii')
    image[directory+index*32:directory+(index+1)*32]=entry(key,32,first,len(data))
image[512:512+len(fat)]=fat;image[(1+fat_sectors)*512:(1+fat_sectors)*512+len(fat)]=fat
out.write_bytes(image)
