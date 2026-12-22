#!/usr/bin/env bash

set -Eeuo pipefail


# ============================================================
# FSANZ REGULATORY ASSISTANT
# INFRASTRUCTURE DEPLOYMENT SCRIPT
#
# Responsibilities:
#
# - Deploy CloudFormation stacks in dependency order
# - Bootstrap the first backend Docker image
# - Test the bootstrap backend image before deployment
# - Bootstrap the initial Cognito administrator
# - Create/update backend CI/CD
# - Create/update frontend CI/CD
# - Ensure backend completes before frontend on first deployment
#
# ============================================================


# ============================================================
# CONFIGURATION
# ============================================================

AWS_REGION="${AWS_REGION:-ap-southeast-2}"
PROJECT_NAME="${PROJECT_NAME:-fsanz}"

GITHUB_OWNER="${GITHUB_OWNER:-food-systems-collective}"
GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-regulatory-compliance-assistant-new-repo}"
GITHUB_BRANCH="${GITHUB_BRANCH:-main}"

GITHUB_CONNECTION_ARN="${GITHUB_CONNECTION_ARN:-}"
PINECONE_SECRET_ARN="${PINECONE_SECRET_ARN:-}"

INITIAL_ADMIN_EMAIL="${INITIAL_ADMIN_EMAIL:-}"

ENABLE_CLOUDTRAIL="${ENABLE_CLOUDTRAIL:-false}"


# ============================================================
# PATHS
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CFN_DIR="$SCRIPT_DIR/cloudformation"


# ============================================================
# LOGGING
# ============================================================

log() {

    echo
    echo "============================================================"
    echo "$1"
    echo "============================================================"

}


# ============================================================
# REQUIRED COMMAND CHECK
# ============================================================

require_command() {

    if ! command -v "$1" >/dev/null 2>&1; then

        echo "ERROR: Required command '$1' is not installed."
        exit 1

    fi

}


require_command aws
require_command docker


# ============================================================
# REQUIRED ENVIRONMENT VARIABLES
# ============================================================

if [ -z "$GITHUB_CONNECTION_ARN" ]; then

    echo "ERROR: GITHUB_CONNECTION_ARN is required."
    exit 1

fi


if [ -z "$PINECONE_SECRET_ARN" ]; then

    echo "ERROR: PINECONE_SECRET_ARN is required."
    exit 1

fi


# ============================================================
# PROJECT NAME GUARD
#
# Current CloudFormation templates contain fsanz export names.
# ============================================================

if [ "$PROJECT_NAME" != "fsanz" ]; then

    echo "ERROR: Current infrastructure templates expect PROJECT_NAME=fsanz."
    exit 1

fi


# ============================================================
# VERIFY AWS SESSION
# ============================================================

log "Checking AWS access"

AWS_ACCOUNT_ID=$(aws sts get-caller-identity \
    --query Account \
    --output text)

echo "AWS Account: $AWS_ACCOUNT_ID"
echo "AWS Region : $AWS_REGION"
echo "Project    : $PROJECT_NAME"


# ============================================================
# CLOUDFORMATION DEPLOY FUNCTION
# ============================================================

deploy_stack() {

    local stack_name="$1"
    local template_file="$2"

    shift 2

    log "Deploying CloudFormation stack: $stack_name"

    aws cloudformation deploy \
        --stack-name "$stack_name" \
        --template-file "$CFN_DIR/$template_file" \
        --region "$AWS_REGION" \
        --capabilities CAPABILITY_NAMED_IAM \
        --no-fail-on-empty-changeset \
        "$@"

    echo "Stack complete: $stack_name"

}


# ============================================================
# GET CLOUDFORMATION EXPORT
# ============================================================

get_export() {

    local export_name="$1"

    aws cloudformation list-exports \
        --region "$AWS_REGION" \
        --query "Exports[?Name=='${export_name}'].Value | [0]" \
        --output text

}


# ============================================================
# CHECK WHETHER PIPELINE EXISTS
# ============================================================

pipeline_exists() {

    local pipeline_name="$1"

    aws codepipeline get-pipeline \
        --name "$pipeline_name" \
        --region "$AWS_REGION" \
        >/dev/null 2>&1

}


# ============================================================
# WAIT FOR PIPELINE EXECUTION
#
# Optional second argument:
#
#   execution ID
#
# If supplied, wait for that exact pipeline execution.
# Otherwise, wait for the latest execution.
# ============================================================

wait_for_pipeline() {

    local pipeline_name="$1"
    local execution_id="${2:-}"

    log "Waiting for pipeline: $pipeline_name"

    local status=""


    for attempt in $(seq 1 180); do

        if [ -n "$execution_id" ]; then

            status=$(aws codepipeline get-pipeline-execution \
                --pipeline-name "$pipeline_name" \
                --pipeline-execution-id "$execution_id" \
                --region "$AWS_REGION" \
                --query "pipelineExecution.status" \
                --output text 2>/dev/null || true)

        else

            status=$(aws codepipeline list-pipeline-executions \
                --pipeline-name "$pipeline_name" \
                --max-results 1 \
                --region "$AWS_REGION" \
                --query "pipelineExecutionSummaries[0].status" \
                --output text 2>/dev/null || true)

        fi


        case "$status" in

            Succeeded)

                echo "$pipeline_name completed successfully."
                return 0
                ;;


            Failed|Stopped|Superseded)

                echo "ERROR: $pipeline_name finished with status: $status"
                exit 1
                ;;


            InProgress)

                echo "$pipeline_name is still running..."
                ;;


            *)

                echo "Waiting for pipeline execution to appear..."
                ;;

        esac


        sleep 10

    done


    echo "ERROR: Timed out waiting for $pipeline_name."
    exit 1

}


# ============================================================
# BOOTSTRAP INITIAL ADMIN
# ============================================================

bootstrap_admin() {

    if [ -z "$INITIAL_ADMIN_EMAIL" ]; then

        echo
        echo "WARNING: INITIAL_ADMIN_EMAIL was not supplied."
        echo "Initial Cognito administrator will not be created."
        echo

        return

    fi


    log "Bootstrapping initial Cognito administrator"


    USER_POOL_ID=$(get_export \
        "${PROJECT_NAME}-user-pool-id")


    if [ -z "$USER_POOL_ID" ] || \
       [ "$USER_POOL_ID" = "None" ]; then

        echo "ERROR: Unable to determine Cognito User Pool ID."
        exit 1

    fi


    if aws cognito-idp admin-get-user \
        --user-pool-id "$USER_POOL_ID" \
        --username "$INITIAL_ADMIN_EMAIL" \
        --region "$AWS_REGION" \
        >/dev/null 2>&1; then


        echo "Administrator already exists."


        COGNITO_USERNAME=$(aws cognito-idp admin-get-user \
            --user-pool-id "$USER_POOL_ID" \
            --username "$INITIAL_ADMIN_EMAIL" \
            --region "$AWS_REGION" \
            --query Username \
            --output text)


    else


        echo "Creating initial administrator..."


        COGNITO_USERNAME=$(aws cognito-idp admin-create-user \
            --user-pool-id "$USER_POOL_ID" \
            --username "$INITIAL_ADMIN_EMAIL" \
            --user-attributes \
                Name=email,Value="$INITIAL_ADMIN_EMAIL" \
                Name=email_verified,Value=true \
            --desired-delivery-mediums EMAIL \
            --region "$AWS_REGION" \
            --query "User.Username" \
            --output text)


    fi


    echo "Adding administrator to Admin group..."


    aws cognito-idp admin-add-user-to-group \
        --user-pool-id "$USER_POOL_ID" \
        --username "$COGNITO_USERNAME" \
        --group-name Admin \
        --region "$AWS_REGION"


    echo "Initial administrator is ready."

}


# ============================================================
# BOOTSTRAP BACKEND IMAGE
#
# ECS cannot start successfully if the ECR repository does
# not contain the image referenced by the task definition.
#
# FIRST DEPLOYMENT:
#
# ECR
#  ↓
# Build image
#  ↓
# Run pytest
#  ↓
# Push :latest
#
# ============================================================

bootstrap_backend_image() {

    log "Checking backend bootstrap image"


    ECR_REPOSITORY_NAME=$(get_export \
        "${PROJECT_NAME}-backend-ecr-name")

    ECR_REPOSITORY_URI=$(get_export \
        "${PROJECT_NAME}-backend-ecr-uri")


    # --------------------------------------------------------
    # If application CI/CD already exists and :latest exists,
    # bootstrap is no longer required.
    # --------------------------------------------------------

    if [ "$BACKEND_PIPELINE_ALREADY_EXISTS" = true ]; then

        if aws ecr describe-images \
            --repository-name "$ECR_REPOSITORY_NAME" \
            --image-ids imageTag=latest \
            --region "$AWS_REGION" \
            >/dev/null 2>&1; then

            echo "Backend CI/CD already exists."
            echo "Backend :latest image already exists."
            echo "Bootstrap image build not required."

            return

        fi

    fi


    echo "Building current backend bootstrap image..."


    ECR_REGISTRY="${ECR_REPOSITORY_URI%%/*}"


    # --------------------------------------------------------
    # ECR LOGIN
    # --------------------------------------------------------

    aws ecr get-login-password \
        --region "$AWS_REGION" |
        docker login \
            --username AWS \
            --password-stdin "$ECR_REGISTRY"


    # --------------------------------------------------------
    # BUILD IMAGE
    # --------------------------------------------------------

    docker build \
        -t "${ECR_REPOSITORY_URI}:latest" \
        "$ROOT_DIR/backend"


    # --------------------------------------------------------
    # TEST IMAGE
    #
    # Do not push/deploy the image if pytest fails.
    # --------------------------------------------------------

    echo "Running backend tests inside bootstrap image..."


    docker run \
        --rm \
        "${ECR_REPOSITORY_URI}:latest" \
        python -m pytest -q


    echo "Bootstrap backend tests passed."


    # --------------------------------------------------------
    # PUSH IMAGE
    # --------------------------------------------------------

    docker push \
        "${ECR_REPOSITORY_URI}:latest"


    echo "Backend bootstrap image pushed successfully."

}


# ============================================================
# PIPELINE NAMES
# ============================================================

BACKEND_PIPELINE_NAME="${PROJECT_NAME}-backend-pipeline"
FRONTEND_PIPELINE_NAME="${PROJECT_NAME}-frontend-pipeline"


# ============================================================
# DETERMINE WHETHER APPLICATION PIPELINES ALREADY EXIST
# ============================================================

if pipeline_exists "$BACKEND_PIPELINE_NAME"; then

    BACKEND_PIPELINE_ALREADY_EXISTS=true

else

    BACKEND_PIPELINE_ALREADY_EXISTS=false

fi


if pipeline_exists "$FRONTEND_PIPELINE_NAME"; then

    FRONTEND_PIPELINE_ALREADY_EXISTS=true

else

    FRONTEND_PIPELINE_ALREADY_EXISTS=false

fi


echo
echo "Backend pipeline already exists : $BACKEND_PIPELINE_ALREADY_EXISTS"
echo "Frontend pipeline already exists: $FRONTEND_PIPELINE_ALREADY_EXISTS"


# ============================================================
# 1. NETWORK
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-network" \
    "network.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 2. SECURITY
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-security" \
    "security.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 3. APPLICATION STORAGE
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-storage" \
    "storage.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 4. COGNITO AUTHENTICATION
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-authentication" \
    "authentication.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 5. INITIAL ADMIN
# ============================================================

bootstrap_admin


# ============================================================
# 6. ECR
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-ecr" \
    "ecr.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 7. DATABASE
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-database" \
    "database.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 8. ECS IAM
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-iam" \
    "iam.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME" \
        PineconeSecretArn="$PINECONE_SECRET_ARN"


# ============================================================
# 9. BOOTSTRAP BACKEND IMAGE
# ============================================================

bootstrap_backend_image


# ============================================================
# 10. BACKEND ECS / ALB
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-backend" \
    "backend.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME" \
        PineconeSecretArn="$PINECONE_SECRET_ARN"


# ============================================================
# 11. FRONTEND HOSTING
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-frontend-hosting" \
    "frontend-hosting.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 12. MONITORING
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-monitoring" \
    "monitoring.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 13. AUDIT
# ============================================================

if [ "$ENABLE_CLOUDTRAIL" = "true" ]; then

    deploy_stack \
        "${PROJECT_NAME}-audit" \
        "audit.yaml" \
        --parameter-overrides \
            ProjectName="$PROJECT_NAME"

else

    log "Skipping CloudTrail audit stack"

    echo "CloudTrail creation is disabled because this AWS"
    echo "environment restricts cloudtrail:CreateTrail through"
    echo "the account permissions boundary."

fi

# ============================================================
# 14. BACKUP
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-backup" \
    "backup.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME"


# ============================================================
# 15. BACKEND CI/CD
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-cicd-backend" \
    "cicd-backend.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME" \
        GitHubConnectionArn="$GITHUB_CONNECTION_ARN" \
        GitHubOwner="$GITHUB_OWNER" \
        GitHubRepository="$GITHUB_REPOSITORY" \
        GitHubBranch="$GITHUB_BRANCH"


# ============================================================
# FIRST DEPLOYMENT / RECOVERY
#
# CASE 1
#
# Backend did not previously exist:
#
#   Creating the pipeline starts its initial execution.
#
# CASE 2
#
# Backend already exists but frontend does not:
#
#   Previous first deployment was incomplete.
#   DetectChanges=false means backend will not automatically
#   restart, so explicitly start a fresh execution.
#
# In both cases:
#
#   Backend must succeed BEFORE frontend CI/CD is created.
#
# ============================================================

if [ "$FRONTEND_PIPELINE_ALREADY_EXISTS" = false ]; then


    if [ "$BACKEND_PIPELINE_ALREADY_EXISTS" = true ]; then


        log "Starting backend pipeline for recovery"


        BACKEND_EXECUTION_ID=$(aws codepipeline start-pipeline-execution \
            --name "$BACKEND_PIPELINE_NAME" \
            --region "$AWS_REGION" \
            --query pipelineExecutionId \
            --output text)


        echo "Backend execution ID: $BACKEND_EXECUTION_ID"


        wait_for_pipeline \
            "$BACKEND_PIPELINE_NAME" \
            "$BACKEND_EXECUTION_ID"


    else


        # Newly-created CodePipeline starts its first execution.
        wait_for_pipeline \
            "$BACKEND_PIPELINE_NAME"


    fi

fi


# ============================================================
# 16. FRONTEND CI/CD
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-cicd-frontend" \
    "cicd-frontend.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME" \
        GitHubConnectionArn="$GITHUB_CONNECTION_ARN" \
        GitHubOwner="$GITHUB_OWNER" \
        GitHubRepository="$GITHUB_REPOSITORY" \
        GitHubBranch="$GITHUB_BRANCH"


# ============================================================
# FIRST DEPLOYMENT
#
# A newly-created frontend pipeline starts its first execution.
#
# Wait until frontend deployment finishes before declaring
# the application deployment complete.
# ============================================================

if [ "$FRONTEND_PIPELINE_ALREADY_EXISTS" = false ]; then


    wait_for_pipeline \
        "$FRONTEND_PIPELINE_NAME"


fi

# ============================================================
# 17. INFRASTRUCTURE COORDINATOR CI/CD
#
# The coordinator stack is initially bootstrapped once
# manually. After that, deploy.sh keeps the coordinator
# pipeline synchronized with the repository.
# ============================================================

deploy_stack \
    "${PROJECT_NAME}-cicd-infrastructure" \
    "cicd-infrastructure.yaml" \
    --parameter-overrides \
        ProjectName="$PROJECT_NAME" \
        GitHubConnectionArn="$GITHUB_CONNECTION_ARN" \
        GitHubOwner="$GITHUB_OWNER" \
        GitHubRepository="$GITHUB_REPOSITORY" \
        GitHubBranch="$GITHUB_BRANCH" \
        PineconeSecretArn="$PINECONE_SECRET_ARN" \
        InitialAdminEmail="$INITIAL_ADMIN_EMAIL" \
        DeploymentStateParameter="${DEPLOYMENT_STATE_PARAMETER:-/${PROJECT_NAME}/deployment/last-successful-commit}"


# ============================================================
# DEPLOYMENT SUMMARY
# ============================================================

CLOUDFRONT_DOMAIN=$(get_export \
    "${PROJECT_NAME}-frontend-cloudfront-domain")


log "Deployment complete"


echo "AWS Account       : $AWS_ACCOUNT_ID"
echo "AWS Region        : $AWS_REGION"
echo "Project           : $PROJECT_NAME"
echo "Backend Pipeline  : $BACKEND_PIPELINE_NAME"
echo "Frontend Pipeline : $FRONTEND_PIPELINE_NAME"

echo
echo "Application URL:"
echo "https://${CLOUDFRONT_DOMAIN}"
echo