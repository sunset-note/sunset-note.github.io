// 카드 이벤트 공개용 자료 만들기: 맥미니에만 두는 원본(card.json)에서 안내문 원문(sum·cond)을 빼고,
// 화면(template.html)과 같은 코드로 미리 읽은 판정 재료(조건 종류·기간, 할 일)만 남긴다.
// 사용: node card_pub.mjs <원본 card.json> <공개 card.json>
import fs from 'node:fs';
const [src, dst] = process.argv.slice(2);
const h = fs.readFileSync(new URL('./template.html', import.meta.url), 'utf8');
const i = h.indexOf('const CDN = (() => {'), e = 'return {parse, judge, elig, NAME, addM, dot, todo, paidOn};\n})();', j = h.indexOf(e, i);
if (i < 0 || j < 0) throw new Error('template.html에서 CDN 코드를 못 찾음');
const CDN = new Function(h.slice(i, j + e.length) + '\nreturn CDN;')();
const d = JSON.parse(fs.readFileSync(src, 'utf8'));
for (const x of d.ev) {
  if (x.sum != null) { const c = CDN.parse({co: x.co, sum: x.sum}), t = CDN.todo({sum: x.sum}); x.cdn = c.map(({k, since, n, alt, one}) => ({k, since, n, alt, one})); x.todo = t; }
  delete x.sum; delete x.cond;
}
for (const x of d.cev || []) delete x.cond;
const out = JSON.stringify(d);
if (/"(sum|cond)":/.test(out)) throw new Error('원문이 남아 있음');
fs.writeFileSync(dst + '.tmp', out); fs.renameSync(dst + '.tmp', dst);
console.log('공개 카드 자료:', d.ev.length, '개, 조건 읽음', d.ev.filter(x => (x.cdn || []).length).length, '개');
