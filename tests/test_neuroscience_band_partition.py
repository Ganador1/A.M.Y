"""Band integration must partition the represented one-sided PSD without gaps."""
import asyncio
import importlib.util
import math
import os
from pathlib import Path
import sys
import types

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def service(monkeypatch):
    # Keep the entire numeric production module. Only BaseService startup is doubled.
    base=types.ModuleType('app.services.base_service')
    class BaseService:
        def __init__(self,*args,**kwargs):pass
    base.BaseService=BaseService
    monkeypatch.setitem(sys.modules,'app.services.base_service',base)
    path=Path(os.environ.get('AMY_NEURO_TEST_SOURCE', ROOT/'atlas/app/domains/neuroscience/services/neuroscience_light_service.py'))
    spec=importlib.util.spec_from_file_location('_partition_test_service',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.NeuroscienceLightService

@pytest.mark.parametrize('fs,n,frequency',[(1000,1001,10),(1000,1002,8),(250,1001,13),(64,65,30),(1,101,.1)])
def test_contiguous_bands_partition_measured_power(service,fs,n,frequency):
    samples=np.sin(2*np.pi*frequency*np.arange(n)/fs).tolist()
    result=asyncio.run(service(fs).analyze_eeg_bandpowers([samples]))
    channel=result['channel_bandpowers'][0]
    total=channel['total_power']
    summed=math.fsum(channel[k] for k in ('delta','theta','alpha','beta','gamma'))
    if total>1e-12:assert summed==pytest.approx(total,rel=1e-12,abs=1e-14)
    else:assert summed==0
    assert result['bandpower_method']=='hann_psd_linear_edges_v2'
    assert result['frequency_support_hz']==pytest.approx([0,(n//2)*fs/n])

@pytest.mark.parametrize('band,expected', [([.5,2.5],5.),([-1,1],1.5),([2,5],8.),([4,6],0.),([1,1],0.)])
def test_integral_of_affine_density_at_fractional_edges(service,band,expected):
    # Density y=1+x on support[0,4]: primitive x+x²/2.
    frequencies=np.array([0.,1.,2.,3.,4.]);density=1+frequencies
    got=service._integrate_spectrum(frequencies,density,band)
    assert got==pytest.approx(expected,abs=1e-14)


def test_sub_bin_interval_keeps_its_area(service):
    # Positive area even if the requested interval contains no FFT sample.
    assert service._integrate_spectrum(np.array([0.,2.,4.]),np.array([3.,3.,3.]),[.5,1.5])==pytest.approx(3.)


def test_split_band_integrals_match_independent_scipy_piecewise_polynomial(service):
    from scipy.interpolate import PPoly
    # Independent polynomial antiderivative, deliberately nonuniform knots.
    f=np.array([0.,.7,1.8,3.1,4.]);p=np.array([1.,2.,.5,3.,2.])
    primitive=PPoly(np.array([np.diff(p)/np.diff(f),p[:-1]]),f)
    expected=primitive.integrate(.4,3.6)
    got=service._integrate_spectrum(f,p,[.4,1.3])+service._integrate_spectrum(f,p,[1.3,3.6])
    assert got==pytest.approx(expected,rel=1e-13,abs=1e-14)
