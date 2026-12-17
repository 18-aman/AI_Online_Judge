"""Disposable visual and load test. Uses only containers created by this process."""
import os
import secrets
import time
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Thread

import docker
import httpx
import uvicorn
from check_stack import start

BASE = "http://127.0.0.1:18181/api"


def exercise():
    with httpx.Client(base_url=BASE, timeout=45, trust_env=False) as api:
        for _ in range(60):
            try:
                if api.get("/health").is_success:
                    break
            except httpx.ConnectError:
                pass
            time.sleep(1)
        credentials = {"username":"preview@example.com", "password":"DemoOnly381"}
        api.post("/auth/register",json={"email":credentials["username"],"password":credentials["password"],"username":"preview"}).raise_for_status()
        token = api.post("/auth/login",data=credentials).raise_for_status().json()["access_token"]
        api.headers["Authorization"]="Bearer "+token
        task=next(p for p in api.get("/problems/").raise_for_status().json() if p["title"]=="Pair sum")
        path="/problems/"+task["id"]
        def read(i):
            before=time.perf_counter()
            response=api.get(["/problems/",path,"/practice","/leaderboard/"][i%4])
            response.raise_for_status()
            return round((time.perf_counter()-before)*1000,1)
        with ThreadPoolExecutor(max_workers=6) as pool:
            before=time.perf_counter()
            durations=sorted(pool.map(read,range(120)))
            print(f"120 reads, 6 clients, {120/(time.perf_counter()-before):.1f} req/s, median {median(durations):.1f}ms, p95 {durations[113]}ms",flush=True)
            def run(i):
                code = "class Solution:\n    def pairSum(self,a,b): return a+b"
                response = api.post(path+"/run",json={"language":"python","code":code,"custom_input":f"{i}\n5"})
                nonce=response.raise_for_status().json()["run_id"]
                for _ in range(180):
                    result=api.get("/problems/runs/"+nonce).raise_for_status().json()
                    if result["status"]!="PENDING":
                        assert result["status"]=="Executed" and result["results"][0]["output"]==str(i+5),result
                        return
                    time.sleep(1)
                raise TimeoutError("Preview job")
            before=time.perf_counter()
            list(pool.map(run,range(4)))
            print(f"4 concurrent custom runs completed in {time.perf_counter()-before:.1f}s",flush=True)
        for _ in range(8):
            api.post(path+"/comments",json={"body":" "})
        assert api.post(path+"/comments", json={"body":" "}).status_code==429
        print("Quota verified. Browser ready at http://127.0.0.1:18181",flush=True)


def main():
    with ExitStack() as stack:
        client=docker.from_env()
        stack.callback(client.close)
        password=secrets.token_hex(16)
        pg=start(client,stack,"postgres:15","5432/tcp",environment={"POSTGRES_PASSWORD":password})
        redis=start(client,stack,"redis:7","6379/tcp")
        os.environ.update(POSTGRES_USER="postgres",POSTGRES_DB="postgres",POSTGRES_SERVER="127.0.0.1",
            POSTGRES_PASSWORD=password,POSTGRES_PORT=pg,SECRET_KEY=secrets.token_hex(32),HARDENED="true",
            REDIS_URL=f"redis://127.0.0.1:{redis}/0",GROQ_API_KEY="")
        from app.site import site
        from app.worker import celery_app
        from celery.contrib.testing.worker import start_worker
        from alembic import command
        from alembic.config import Config
        from sample_problems import seed
        from app.core.database import engine
        for i in range(60):
            try:
                with engine.connect():
                    break
            except Exception:
                if i==59: raise
                time.sleep(1)
        command.upgrade(Config("alembic.ini"),"head")
        seed()
        with start_worker(celery_app,pool="solo",perform_ping_check=False,shutdown_timeout=45):
            server=uvicorn.Server(uvicorn.Config(site,host="127.0.0.1",port=18181,log_level="warning",proxy_headers=False))
            thread=Thread(target=server.run,daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started: break
                    time.sleep(.1)
                assert server.started
                exercise()
                marker=Path("venv/preview.stop")
                for _ in range(1200):
                    if marker.exists():
                        marker.unlink()
                        break
                    time.sleep(1)
            finally:
                server.should_exit=True
                thread.join(10)


if __name__=="__main__":
    main()
