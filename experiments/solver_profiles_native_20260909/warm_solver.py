"""Persistent HiGHS LP basis between changing linearized subproblems."""
from types import SimpleNamespace
import time
import highspy
import numpy as np
from scipy.sparse import csr_matrix

class Solver:
    def __init__(self, method="simplex"):
        if method not in ("simplex","ipm"): raise ValueError("Unknown LP method")
        self.method=method
        self.h=None;self.basis=None

    def new_solver(self):
        self.h=highspy.Highs()
        for key,value in [('output_flag',False),('threads',1),('solver',self.method),('presolve','off')]:
            assert self.h.setOptionValue(key,value)==highspy.HighsStatus.kOk

    def solve(self,jac,values,bounds,seconds):
        start=time.monotonic();n=jac.shape[1]
        # A fresh timer per call avoids HiGHS's cumulative run-time limit.
        # The mathematical basis statuses alone persist between subproblems.
        self.new_solver()
        run_time_before=self.h.getRunTime()
        assert run_time_before==0.0
        matrix=csr_matrix(np.vstack([np.column_stack([-jac,np.ones(len(values))]),np.r_[np.ones(n),0.]]))
        lp=highspy.HighsLp();lp.num_col_=n+1;lp.num_row_=len(values)+1
        lp.col_cost_=np.r_[np.zeros(n),-1.];lp.col_lower_=[a for a,b in bounds];lp.col_upper_=[b for a,b in bounds]
        lp.row_lower_=np.r_[np.full(len(values),-highspy.kHighsInf),0.];lp.row_upper_=np.r_[values,0.]
        lp.a_matrix_.format_=highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_=matrix.indptr.astype(np.int32);lp.a_matrix_.index_=matrix.indices.astype(np.int32);lp.a_matrix_.value_=matrix.data
        pass_status=self.h.passModel(lp)
        if pass_status==highspy.HighsStatus.kError:
            raise RuntimeError('HiGHS rejected model: '+str(pass_status))
        # kWarning can mean tiny matrix entries were dropped. Such a model
        # may propose only: feasibility below is checked on the ORIGINAL A.
        _,small_matrix_value=self.h.getOptionValue('small_matrix_value')
        reused=False
        if self.method=="simplex" and self.basis is not None and len(self.basis.col_status)==n+1 and len(self.basis.row_status)==len(values)+1:
            reused=self.h.setBasis(self.basis)==highspy.HighsStatus.kOk
        self.h.setOptionValue('time_limit',max(.001,min(30.,seconds-(time.monotonic()-start))))
        status=self.h.run();model_status=self.h.getModelStatus();info=self.h.getInfo();solution=self.h.getSolution()
        b=self.h.getBasis()
        if b.valid:self.basis=b
        x=np.asarray(solution.col_value,dtype=float)
        feasible=False;violation=None
        if solution.value_valid and len(x)==n+1 and np.all(np.isfinite(x)):
            ax=matrix@x;lo=np.array(lp.col_lower_);hi=np.array(lp.col_upper_)
            violation=float(max(np.max(ax[:-1]-values),abs(ax[-1]),np.max(lo-x),np.max(x-hi),0.))
            feasible=violation<=1e-7
        return SimpleNamespace(success=feasible,status=0 if model_status==highspy.HighsModelStatus.kOptimal else 1,x=x if feasible else None),{
            'pass_model_status':str(pass_status),'small_matrix_value':small_matrix_value,
            'small_nonzero_entries':int(np.sum((abs(matrix.data)>0)&(abs(matrix.data)<=small_matrix_value))),
            'version':self.h.version(),'basis_reused':reused,'model_status':str(model_status),'run_status':str(status),
            'primal_proposal_feasible':feasible,'maximum_constraint_violation':violation,
            'solver_method':self.method,'simplex_iterations':info.simplex_iteration_count,'ipm_iterations':info.ipm_iteration_count,'crossover_iterations':info.crossover_iteration_count,'elapsed':time.monotonic()-start,
            'solver_run_time_before':run_time_before,'solver_run_time_after':self.h.getRunTime(),
            'scope':'floating LP proposal; caller must check nonlinear objective and exact final witness'}
