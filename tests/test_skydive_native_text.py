"""Synthetic Windows UIA adapter; no actual OS input, screen access or COM activation."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from desktop.bridge.native_text import locate_visible
from desktop.bridge.protocol import Refused
from desktop.bridge.windows_editor import Revision, Target, NOTEPAD_NOTE


class TextGeometryTests(TestCase):
    def setUp(self):
        self.element=SimpleNamespace(CurrentNativeWindowHandle=11,CurrentProcessId=22,
            CurrentControlType=50004,CurrentIsOffscreen=False,CurrentIsPassword=False,CurrentIsEnabled=True)
        self.r=Revision(Target(10,11,22,NOTEPAD_NOTE),(100,200,400,200),18,0,b"test")
        self.match=Mock()
        self.match.Compare.return_value=True
        self.match.CompareEndpoints.return_value=0
        self.match.GetBoundingRectangles.return_value=(150,240,80,20)
        self.range=Mock()
        self.range.FindText.return_value=self.match
        self.regions=Mock(Length=1)
        self.regions.GetElement.return_value=self.range
        self.pattern=Mock()
        self.pattern.GetVisibleRanges.return_value=self.regions
    def locate(self,hit=lambda x,y:True):
        return locate_visible(self.element,self.pattern,self.r,"Account",hit)
    def test_visible_exact_query_and_center(self):
        self.assertEqual(self.locate(),{"label":"Account","x":22.5,"y":25.0})
        self.assertEqual(self.range.FindText.call_count,2)
        self.range.FindText.assert_any_call("Account",False,True)
        self.range.FindText.assert_any_call("Account",True,True)
        self.assertNotIn("GetText",str(self.pattern.mock_calls))
        self.assertNotIn("DocumentRange",str(self.pattern.mock_calls))
    def test_wrong_window_process_password_type_covered(self):
        for field,value in [("CurrentNativeWindowHandle",12),("CurrentProcessId",23),
                            ("CurrentIsPassword",True),("CurrentIsOffscreen",True),
                            ("CurrentIsEnabled",False),("CurrentControlType",50000)]:
            with self.subTest(field=field):
                before=getattr(self.element,field)
                setattr(self.element,field,value)
                with self.assertRaises(Refused):self.locate()
                setattr(self.element,field,before)
        self.pattern.GetVisibleRanges.assert_not_called()
        with self.assertRaises(Refused):self.locate(lambda x,y:False)
    def test_ambiguous_and_missing(self):
        self.regions.Length=2
        with self.assertRaises(Refused):self.locate()
        self.regions.Length=1
        self.match.Compare.return_value=False
        with self.assertRaises(Refused):self.locate()
        self.match.Compare.return_value=True
        self.range.FindText.return_value=None
        with self.assertRaises(Refused):self.locate()
        self.regions.Length=100
        self.range.FindText.reset_mock()
        with self.assertRaises(Refused):self.locate()
        self.range.FindText.assert_not_called()
    def test_unsafe_rectangles_and_range_bounds(self):
        for rect in [(),(150,240,80,0),(float("nan"),240,80,20),(98,240,80,20),
                     (150,390,80,20),(150,240,80,20,150,270,80,20)]:
            self.match.GetBoundingRectangles.return_value=rect
            with self.subTest(rect=rect),self.assertRaises(Refused):self.locate()
        self.match.GetBoundingRectangles.return_value=(150,240,80,20)
        self.match.CompareEndpoints.side_effect=[-1,0]
        with self.assertRaises(Refused):self.locate()
