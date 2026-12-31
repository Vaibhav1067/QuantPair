# Deploying QuantPair

## Vercel (the live demo)
https://quantpair-six.vercel.app is two Vercel projects built from this repository. Both redeploy on every push to `main`.

| Project | Root directory | Config |
|---|---|---|
| `quantpair-api` | `/` | `vercel.json`: the FastAPI engine in public mode |
| `quantpair` | `web` | `web/vercel.json`: the Next.js site, forwarding `/api` to the engine |

Serverless machines share no memory, so the browser keeps the short list of steps taken and sends it with each request
to `POST /api/run`; a machine that has not seen the session replays them first. Discovery results for the demo data
are stored in `src/quantpair/data/demo_discovery.json.gz`. Rebuild that file if the demo data or the tests change:
`PYTHONPATH=src python -m quantpair.data.demo_cache`.

# AWS (alternative, not in use)

One small EC2 server runs the engine, the website and an HTTPS proxy. The site runs in **public mode**
(`QP_PUBLIC=1`): synthetic demo data only, no provider keys, no shared files, and one heavy computation at a time.

## Cost
AWS's sign-up of September 2026 gives most new customers a free plan without a card: 100 USD in credits, up to 100
more for completing activities, for **six months or until the credits run out**. After that AWS suspends the account
unless you upgrade. A `t3.small` with a public address uses roughly 20 USD of credits a month (an estimate; check the
EC2 pricing page for your Region), so 100 USD lasts about five months.

## Steps
1. Create an account at https://aws.amazon.com and stay on the **Free** plan.
2. In the console open **EC2 > Launch instance**.
   - Name: `quantpair`
   - Image: **Ubuntu Server 24.04 LTS**, 64-bit (x86)
   - Type: **t3.small**
   - Key pair: *Proceed without a key pair*
   - Network: untick SSH, tick **Allow HTTPS** and **Allow HTTP** from the internet
   - Storage: 20 GiB gp3
   - Advanced details > **User data**: paste all of [`aws-user-data.sh`](aws-user-data.sh)
3. Launch, then wait 10 to 15 minutes for the first build.
4. Copy the instance's public IPv4 address. For `1.2.3.4` the site is `https://1-2-3-4.sslip.io`.

If it does not load, use **Actions > Monitor and troubleshoot > Get system log**.

## Good to know
- Stopping and starting the instance changes its address, and so the link. A reboot does not. An Elastic IP keeps it.
- To deploy a newer version: terminate the instance and launch another one the same way.
- To stop using credits: terminate the instance.
