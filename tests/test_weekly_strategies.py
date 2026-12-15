from datetime import date
import math
import statistics
import unittest
from test_research import asset
import weekly_strategies as s
import weekly_hub as w


class WeeklyStrategies(unittest.TestCase):
    def test_dual_rank_positive_cash_and_single(self):
        def weights(**returns):
            return s.decide('dual',{k:dict(momentum=v) for k,v in returns.items()}, {})[0]
        self.assertEqual(weights(A=.1),{'A':1})
        self.assertEqual(weights(A=0),{'A':0})
        self.assertEqual(weights(A=.1,B=0,C=-.1),{'A':.5,'B':0,'C':0})
        self.assertEqual(weights(C=.1,B=.1,A=.1),{'A':.5,'B':.5,'C':0})

    def test_bands_state_transitions(self):
        old=0
        for price,expected in [(100,0),(89,1),(96,1),(100,.5),(101,.5),(110,0),(99,0)]:
            old,_=s.reversion(dict(price=price,lower=90,mid=100,upper=110),old)
            self.assertEqual(old,expected)
        self.assertEqual(s.band(dict(price=100,lower=100,upper=100)),0)

    def test_regime_priority(self):
        x=dict(price=108,annual=.4,spread=4,sma60=100,r20=.03,lower=90,upper=110,mid=100)
        self.assertAlmostEqual(s.regime(x,0)[0],.375)
        x['annual']=.1
        self.assertEqual(s.regime(x,0)[0],1.)
        self.assertEqual(s.regime(dict(x,spread=1,price=89),0)[0],1.)
        self.assertEqual(s.regime(dict(x,spread=-5,price=89),0)[0],.2)
        self.assertEqual(s.regime(dict(x,price=98),0)[0],.5)

    def test_ensemble(self):
        x=dict(price=89,lower=90,upper=110,rsi=26,macdGap=1,spread=4,r20=.03)
        self.assertEqual(s.ensemble(x)[0],1.)
        self.assertEqual(s.ensemble(dict(x,price=111,rsi=75,macdGap=-1,spread=-1,r20=-.01))[0],0)
        self.assertEqual(s.ensemble(dict(x,price=100,rsi=50,macdGap=0,spread=0,r20=0))[0],.5)

    def test_basket_fx_and_future(self):
        stock=asset('A',[10]*30,'USD')
        fx=asset('KRW=X',[1000+30*(i%2) for i in range(30)])['bars']
        t=fx[21]['ts']-3600
        history=s.portfolio_history({'A':stock},fx)
        vol=s.basket_vol(history,t)
        self.assertAlmostEqual(vol,statistics.pstdev([.03,1000/1030-1])*math.sqrt(252))
        self.assertAlmostEqual(s.target(vol),.15/vol)
        self.assertEqual(s.target(0),1.)
        fx[21]['price']=3000
        self.assertEqual(s.basket_vol(s.portfolio_history({'A':stock},fx),t),vol)
        with self.assertRaises(s.InputError):
            s.basket_vol(history, t-86400)

    def test_no_future_features(self):
        bars=asset('A',list(range(100,180)),start=date(2020,1,1))['bars']
        t=bars[60]['ts']
        before=s.features(bars,t,w.indicators(bars,t))
        self.assertAlmostEqual(before['momentum'],.6)
        bars[61]['price']=9876
        self.assertEqual(s.features(bars,t,w.indicators(bars,t)),before)
