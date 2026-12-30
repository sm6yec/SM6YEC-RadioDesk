import sys,unittest
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent
RES=BASE/'Resources'
if not RES.exists():RES=BASE/'SM6YEC RadioDesk 2.1.app/Contents/Resources'
sys.path.insert(0,str(RES))
from spot_selection import select_spots

class SelectionTests(unittest.TestCase):
 def sample(self,id,age,**kw):return dict(id=id,call='SM6YEC',band='20 m',mode='CW',hz=14020000,time=10000-age,**kw)
 def test_newest_call_band_mode_wins_even_when_frequency_changes(self):
  old=self.sample('old',200);new=self.sample('new',100);new['hz']=14030000
  self.assertEqual(select_spots([new,old],1800,10000),[new])
  self.assertEqual(select_spots([old,new],1800,10000),[new])
 def test_other_bands_and_modes_are_kept(self):
  a=self.sample('a',100);b={**a,'id':'b','band':'40 m','hz':7020000};c={**a,'id':'c','mode':'USB','hz':14200000}
  self.assertEqual(len(select_spots([a,b,c],1800,10000)),3)
 def test_all_age_choices_and_default(self):
  data=[self.sample(str(i),age) for i,age in enumerate((899,1799,2699,3599,3601))]
  # Distinct calls prevent dedup from obscuring the age boundary.
  for i,s in enumerate(data):s['call']='K%dAA'%i
  for age,count in ((900,1),(1800,2),(2700,3),(3600,4)):
   self.assertEqual(len(select_spots(data,age,10000)),count)
  self.assertEqual(len(select_spots(data,now=10000)),2)
 def test_ties_case_and_invalid_times_are_deterministic(self):
  a=self.sample('a',10);b={**a,'id':'b','call':'sm6yec','mode':'cw'}
  invalid=[{**a,'time':None},{**a,'time':True},{**a,'time':float('nan')},{**a,'time':10301}]
  self.assertEqual(select_spots([a,b]+invalid,1800,10000),[b])
 def test_input_not_mutated(self):
  data=[self.sample('old',200),self.sample('new',100)];before=[dict(s) for s in data]
  select_spots(data,1800,10000);self.assertEqual(data,before)

if __name__=='__main__':unittest.main()
