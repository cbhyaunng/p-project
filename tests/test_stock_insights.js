const test=require('node:test'),assert=require('node:assert/strict');
const {series,accountKey,definitions}=require('../static/stock-insights.js');
const points=a=>a.map(price=>({price}));
test('stock series respect warm-up, flat prices and drawdown',()=>{
 const h=series(points(Array(60).fill(50).concat([40,55])));
 assert.equal(h.sma20[18],null);assert.equal(h.sma20[19],50);
 assert.equal(h.sma60[58],null);assert.equal(h.sma60[59],50);
 assert.equal(h.rsi[13],null);assert.equal(h.rsi[14],50);
 assert.equal(h.rsi[60],0);assert.equal(h.macd[59],0);
 assert.ok(Math.abs(h.drawdown[60]+.2)<1e-9);assert.equal(h.drawdown[61],0);
});
test('MACD signal and histogram use the correct EMA spans',()=>{
 const h=series(points([10,15]));
 const d=5*(2/13-2/27);
 assert.ok(Math.abs(h.macd[1]-d)<1e-10);
 assert.ok(Math.abs(h.signal[1]-d*.2)<1e-10);
 assert.ok(Math.abs(h.histogram[1]-d*.8)<1e-10);
});
test('technical, risk and financial metrics and filing labels have help text',()=>{
 for(const k of ['last','sma20','sma60','macd','signal','histogram','rsi','drawdown','mdd','beta','volatility','var95','cvar95','returnRate','returnOnEquity','operatingMargins','revenueGrowth','debtToEquity','priceToBook','trailingPE','totalRevenue'])assert.ok(definitions[k],k);
 for(const l of ['영업이익(손실)','연결총당기순이익','부채총계','자본총계','영업 현금흐름','현금 및 현금성 자산','유동부채','유동자산','순매출','자산','기간'])assert.ok(definitions[accountKey(l)],l);
});
