const text=(value,date,suffix='')=>value==null||value===''?'—':date?new Intl.DateTimeFormat('en-GB',{dateStyle:'medium',timeStyle:'medium',timeZone:'Asia/Bangkok'}).format(new Date(value)):`${value}${suffix}`;
const num=value=>value==null||value===''?'—':Number(value).toFixed(2);
const thaiDate=value=>new Intl.DateTimeFormat('th-TH',{dateStyle:'full',timeZone:'Asia/Bangkok'}).format(new Date(`${value}T00:00:00+07:00`));
const todayThai=()=>{const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Bangkok',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());return `${parts.find(p=>p.type==='year').value}-${parts.find(p=>p.type==='month').value}-${parts.find(p=>p.type==='day').value}`;};
function statusThai(status){return ({HEALTHY:'ปกติ',MARKET_CLOSED:'ตลาดปิด',STALE:'ข้อมูลล่าช้า',NO_DATA:'ยังไม่มีข้อมูล',ERROR:'ผิดพลาด'}[status]||status||'ไม่ทราบสถานะ');}

export { text, num, thaiDate, todayThai, statusThai };
