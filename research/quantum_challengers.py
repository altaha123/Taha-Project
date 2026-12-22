"""Fixed-vintage challengers. Same rows, features, horizon and calibration period."""
import json
import numpy as np
import pandas as pd
import torch
from torch import nn
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from quantum_lab import CACHE, KEYS, beta, split, reliability

torch.set_num_threads(2)
torch.manual_seed(298)


def neighbours(df):
    """One graph convolution. Edges to the five most correlated return traces on that date."""
    raw = df[list(beta.RETURNS)].to_numpy(dtype=np.float32)
    traces = raw - raw.mean(axis=1,keepdims=True)
    traces /= np.maximum(np.linalg.norm(traces,axis=1,keepdims=True),1e-7)
    dest = np.zeros((len(raw),5),dtype=int)
    for ids in df.groupby('idx',sort=False).indices.values():
        r = traces[ids]
        sim = r@r.T
        np.fill_diagonal(sim,-np.inf)
        dest[ids] = ids[np.argpartition(-sim,4,axis=1)[:,:5]]
    return dest


class Sequence(nn.Module):
    """LSTM with static covariates, optionally adding TFT-style gates and attention."""
    def __init__(self, style):
        super().__init__()
        self.style = style
        self.project = nn.Linear(len(KEYS),12)
        self.cell = nn.LSTM(1,12,batch_first=True)
        if style=='fusion':
            self.selection = nn.Linear(len(KEYS),len(KEYS))
            self.gate = nn.Sequential(nn.Linear(24,24),nn.GLU())
            self.attend = nn.MultiheadAttention(12,3,batch_first=True)
            self.norm = nn.LayerNorm(12)
        self.out = nn.Sequential(nn.Linear(24,12),nn.SiLU(),nn.Linear(12,1))

    def forward(self, x, series):
        if self.style=='fusion':
            x=x*torch.softmax(self.selection(x),dim=1)*x.shape[1]
        context=self.project(x)
        seq,_=self.cell(series.unsqueeze(-1))
        last=seq[:,-1]
        if self.style=='fusion':
            enriched=seq+context[:,None,:]
            attention,_=self.attend(enriched[:,-1:],enriched,enriched,need_weights=False)
            last=self.norm(last+self.gate(torch.cat([attention[:,0],context],axis=1)))
        return self.out(torch.cat([last,context],axis=1)).flatten()


class PeerGraph(nn.Module):
    def __init__(self):
        super().__init__()
        self.layer = nn.Linear(len(KEYS),16)
        self.output = nn.Sequential(nn.Linear(32,16),nn.ReLU(),nn.Linear(16,1))

    def forward(self,x,peer):
        h=torch.relu(self.layer(x))
        message=torch.relu(self.layer(peer)).mean(dim=1)
        return self.output(torch.cat([h,message],axis=1)).flatten()


def neural(model,x,extra,train,ev,y):
    opt=torch.optim.AdamW(model.parameters(),lr=.005)
    x=torch.from_numpy(x)
    y=torch.from_numpy(y.astype('float32'))
    extra=torch.from_numpy(extra)
    def batch(i):
        return model(x[i],x[extra[i]] if isinstance(model,PeerGraph) else extra[i])
    rng=np.random.default_rng(28)
    for epoch in range(4):
        perm=rng.permutation(np.flatnonzero(train))
        for a in range(0,len(perm),1024):
            i=perm[a:a+1024]
            loss=nn.functional.binary_cross_entropy_with_logits(batch(i),y[i])
            opt.zero_grad()
            loss.backward()
            opt.step()
    with torch.no_grad():
        model.eval()
        return torch.cat([batch(s) for s in np.array_split(np.flatnonzero(ev),180)]).sigmoid().numpy()


def kernel(x):
    """Four simulated qubits. RY encodings, nearest-neighbour CZ and a second RY layer."""
    bits=(np.arange(16)[:,None]>>np.arange(4))&1
    phase=(-1.)**(bits[:,:-1]*bits[:,1:]).sum(axis=1)
    amp=np.ones((len(x),16),dtype=np.float32)
    for k in range(4):
        t=x[:,k:k+1]*.5
        amp*=np.where(bits[:,k],np.sin(t),np.cos(t))
    amp*=phase
    for k in range(4):
        t=x[:,4+k:5+k]*.5
        amp=amp*np.cos(t)+amp[:,np.arange(16)^(1<<k)]*np.sin(t)*np.where(bits[:,k],1.,-1.)
    return amp.astype('float32')


def compare():
    import lightgbm as lgb
    import catboost as cb
    import xgboost as xgb
    df=pd.read_pickle(CACHE/'panel.pkl')
    days=json.loads((CACHE/'calendar.json').read_text())
    train,cal,test=split(df,2024,10,days)
    test=(df.date.to_numpy()>="2024")&(df.idx.to_numpy()+10<len(days))
    ev=cal|test
    y=df.y10.to_numpy()
    x=df[KEYS].to_numpy(dtype='float32')
    x=np.clip((x-x[train].mean(0))/np.maximum(x[train].std(0),1e-6),-6,6)
    info={}
    def record(key,p):
        ic=IsotonicRegression(out_of_bounds='clip').fit(p[cal[ev]],y[cal])
        prob=ic.predict(p[test[ev]])
        result=reliability(y[test],prob)
        result['raw_auc']=reliability(y[test],p[test[ev]])['auc']
        ranked=df.loc[test,['idx','symbol','y10','r10']].assign(score=p[test[ev]])
        top=ranked.sort_values('score',ascending=False,kind='stable').groupby('idx',sort=False).head(3)
        result.update(hits=round(100*top.y10.fillna(0).mean(),2),net=round(top.r10.mean()-.49,2),
                      unknown=int(top.y10.isna().sum()),signals=len(top))
        info[key]=result
        print(key,result,flush=True)
        (CACHE/'challengers.json').write_text(json.dumps(info))
    record('Range',df.loc[ev,'atr_pct'].to_numpy())
    for k,model in [
        ('LightGBM',lgb.LGBMClassifier(n_estimators=60,num_leaves=8,learning_rate=.09,n_jobs=2,verbosity=-1)),
        ('CatBoost',cb.CatBoostClassifier(iterations=60,depth=4,learning_rate=.1,thread_count=2,verbose=False,allow_writing_files=False,random_seed=28)),
        ('XGBoost',xgb.XGBClassifier(n_estimators=48,max_depth=3,learning_rate=.10,reg_lambda=20,min_child_weight=100,random_state=13,n_jobs=2,tree_method='hist'))]:
        model.fit(x[train],y[train])
        record(k,model.predict_proba(x[ev])[:,1])
    # Gaussian prior and a Laplace approximation to Bayesian logistic regression.
    def bayes(a):
        model=LogisticRegression(C=.02,max_iter=300).fit(a[train],y[train])
        p=model.predict_proba(a[train])[:,1]
        z=np.column_stack([a,np.ones(len(a))])
        h=z[train].T@(z[train]*(p*(1-p))[:,None])
        cov=np.linalg.inv(h+np.diag([50.]*(z.shape[1]-1)+[0.]))
        v=((z[ev]@cov)*z[ev]).sum(axis=1)
        return 1/(1+np.exp(-model.decision_function(a[ev])/np.sqrt(1+np.pi*v/8)))
    record('Bayesian logit',bayes(x))
    a=kernel(x[:,[9,4,1,13,14,6,15,21]])
    centres=a[np.random.default_rng(14).choice(np.flatnonzero(train),32,replace=False)]
    record('Quantum kernel',bayes((a@centres.T)**2))
    seq=np.clip(df[list(beta.RETURNS)].to_numpy(dtype='float32')*30,-6,6)
    for style in ('LSTM','fusion'):
        record('Temporal fusion' if style=='fusion' else style,neural(Sequence(style),x,seq,train,ev,y))
    record('Peer graph',neural(PeerGraph(),x,neighbours(df),train,ev,y))


if __name__=='__main__':
    compare()
