from fastapi import FastAPI
from core.lifespan import lifespan
from routes import base, data, nlp
from core.metrics import setup_metrics

# Initialisation of FastAPI with the lifespan
app = FastAPI(lifespan=lifespan)

# TODO: Add middleware
setup_metrics(app)

# Inclusion of routers
app.include_router(base.base_router)
app.include_router(data.data_router)
app.include_router(nlp.nlp_router)
