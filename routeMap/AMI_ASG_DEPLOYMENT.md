# AMI and ASG Deployment Architecture

Date: 2026-07-15

Status: accepted for the dev environment

## 1. Final Decision

The deployment system has three separate owners:

1. Terraform creates and maintains the AWS infrastructure and EC2 user-data.
2. Packer creates an immutable backend AMI and does not manage runtime configuration.
3. GitHub Actions validates pull requests, builds a new AMI after merge, and rolls the backend
   Auto Scaling Group to the new AMI.

The final release path is:

```text
pull request
-> test and Packer validation
-> merge to main
-> Packer builds a new AMI
-> GitHub Actions creates a new Launch Template version
-> GitHub Actions starts an ASG Instance Refresh
-> Terraform-provided user-data configures each replacement EC2
-> ASG health checks accept healthy instances and remove old instances
```

An AMI is never applied to a running EC2 in place. Updating all backend EC2 instances means
replacing them through an Auto Scaling Group rolling refresh.

## 2. Ownership Boundaries

### 2.1 Terraform

Terraform is implemented separately from this backend repository and owns:

- VPC, subnets, routing, and security groups;
- database and other persistent infrastructure;
- IAM roles and EC2 instance profiles;
- load balancer, target group, and health-check configuration;
- the backend Launch Template and Auto Scaling Group;
- Launch Template user-data;
- generation of `/opt/personal-lora-backend/.env` during EC2 startup;
- systemd startup after runtime configuration is present.

Terraform must initially configure the backend ASG with a standard Launch Template and a numeric
Launch Template version. The deployment workflow intentionally rejects `$Latest`, `$Default`, and
Mixed Instances Policy configurations because deterministic rollback requires a concrete source
version.

### 2.2 Packer

Packer owns only the machine image. It:

- starts from the Canonical Ubuntu 24.04 base AMI;
- installs operating-system and Python dependencies;
- creates the `personal_lora` service account;
- installs the backend under `/opt/personal-lora-backend`;
- installs the systemd unit without enabling or starting it;
- requires IMDSv2 and encrypts the AMI root volume;
- tags the AMI with the Git commit and GitHub run ID;
- exports the AMI ID through `manifest.json`.

Packer must never:

- generate or copy `.env`;
- receive application secrets as Packer variables;
- generate Terraform user-data;
- create the final application EC2 instances;
- update the Launch Template or Auto Scaling Group.

### 2.3 GitHub Actions

The PR workflow `.github/workflows/check.yml` owns verification only:

- checkout;
- Python 3.11 setup;
- disposable PostgreSQL service;
- Alembic migration against the disposable database;
- pytest;
- Packer format and configuration validation.

The post-merge workflow `.github/workflows/build-ami-and-launch-dev.yml` owns release orchestration:

- run only after a PR is merged to `main`, or by manual dispatch from `main`;
- authenticate only to the dev AWS account;
- package the exact merged Git revision;
- build and export the AMI ID;
- copy the Terraform-created Launch Template version while overriding only `ImageId`;
- start an ASG rolling Instance Refresh with skip-matching and automatic rollback;
- wait for a terminal refresh result;
- verify that the ASG uses the new numeric Launch Template version.

The workflow does not call `ec2:RunInstances` for a standalone application instance.

## 3. Terraform and Workflow Contract

Terraform must expose the following existing AWS resource identifiers to GitHub repository secrets:

```text
DEV_LAUNCH_TEMPLATE_ID
DEV_AUTO_SCALING_GROUP_NAME
```

The deployment workflow also requires:

```text
AWS_DEV_ACCESS_KEY_ID
AWS_DEV_SECRET_ACCESS_KEY
AWS_DEV_SESSION_TOKEN       # optional for credentials that do not use a session token
AWS_DEV_ACCOUNT_ID
AWS_REGION
```

All secret names use uppercase letters and underscores. No demo credential is accepted.

`AWS_DEV_ACCOUNT_ID` is passed to `configure-aws-credentials` as an account allowlist. A credential
that resolves to any other AWS account must fail before Packer or ASG mutation begins.

Terraform owns the structural Launch Template content, including user-data, network interfaces,
instance profile, storage, and tags. The workflow creates a child Launch Template version from the
version currently attached to the ASG and changes only its AMI ID. Therefore all Terraform-created
settings are inherited unchanged.

Terraform and the release workflow must not fight over the deployed image version. Terraform owns
the base resource definition; the release workflow owns the currently deployed numeric Launch
Template version. A later Terraform apply must not silently restore an older AMI or older ASG
version.

## 4. Runtime Environment Decision

The accepted dev implementation uses systemd `EnvironmentFile`:

```text
/opt/personal-lora-backend/.env
```

The file is absent from the source archive and AMI. Terraform-generated user-data writes it when a
new EC2 boots, applies restrictive permissions, and then enables and starts
`personal-lora-backend.service`.

Packer installs the service but leaves it disabled. This prevents the service from racing ahead of
cloud-init before `.env` exists.

AWS application access keys must not be placed in the runtime `.env`. EC2 application calls to S3
and SQS use the Terraform-created instance profile and boto3 default credential chain.

This raw user-data secret injection is accepted for the dev phase only. Secret values can be present
in Terraform state and EC2 user-data, so state encryption and restricted IAM access are required.
The design can later switch the user-data implementation to Secrets Manager without rebuilding the
Packer boundary.

## 5. Database Migration Boundary

The PR workflow proves that all committed migrations can upgrade a fresh disposable PostgreSQL
database.

Cloud database migration is a release operation and must execute exactly once per deployment. It
must not run concurrently from every replacement EC2 during an ASG refresh. The Terraform/user-data
implementation must provide a dedicated migration runner or another single-execution mechanism
before database-changing releases are enabled.

Rolling releases also require backward-compatible migrations while old and new application
instances coexist. Destructive schema removal must occur in a later release after all old instances
have been removed.

## 6. Refresh and Rollback Behavior

The release workflow uses the ASG health policy created by Terraform. It does not invent capacity,
warmup, or minimum healthy percentages in the backend repository.

Each refresh uses:

- a concrete desired Launch Template version;
- rolling replacement;
- skip matching so instances already using the new AMI are not replaced again;
- automatic rollback when the refresh fails;
- a 90-minute workflow polling window.

Only `Successful` is a successful deployment. `Failed`, `Cancelled`, `RollbackFailed`, and
`RollbackSuccessful` all fail the GitHub Actions job. A successful rollback means service was
restored, not that the new release succeeded.

## 7. Superseded Deployment

The previous `.github/workflows/deploy.yml` SSH workflow is removed. It pulled source code directly
onto one EC2 and could run at the same time as the AMI workflow. It is incompatible with immutable
AMI deployment and ASG ownership.

## 8. Out of Scope

This decision does not implement Terraform. It defines only the resource contract that the separate
Terraform project must satisfy.

AMI retention, snapshot cleanup, application database migration execution, and production secret
management require separate implementation before a production rollout.
