"""Multidisciplinary entry point. Explicit new output directory and opt-in required."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from experiments.multidisciplinary_portfolio_20261005.campaign_runner import cli
if __name__=='__main__':cli('multidisciplinary')
