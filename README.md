P000467SE – GLOBAL FOOD LABELLING COMPLIANCE PLATFORM

Client: Food Systems Collective
Project ID: P000467SE
Release: Final Project Release
Version: 1.0

GitHub Repository:
https://github.com/food-systems-collective/regulatory-compliance-assistant-new-repo



1. PROJECT OVERVIEW

The Global Food Labelling Compliance Platform is an AI-assisted system developed for Food Systems Collective to help users review food-label information and obtain regulatory guidance.

The final validated implementation focuses on FSANZ requirements and includes user authentication, administrator-approved access, food label processing, AI-assisted compliance checking, regulatory question-and-answer functionality and citation-supported responses.

The solution uses a React/TypeScript frontend, FastAPI backend, PostgreSQL database, Amazon Cognito, Amazon Bedrock, Pinecone and AWS cloud services.

The final project release is deployed in the RMIT AWS environment. Additional jurisdictions can be supported in future by adding and validating the required regulatory data, retrieval content and compliance rules.


2. PRODUCT PACKAGE CONTENTS

The final delivered product is provided as:

P000467SE-product.zip

The package contains:

1. readme.txt
   Provides release information, installation and running guidance, repository and deployed application URLs, access information, change history and handover notes.

2. P000467SE-source.zip
   Contains the final project source code and required project assets. Compiled files are not included.

3. data.txt
   Contains database, connection, configuration and data-management information required for project handover.

4. P000467SE-demo.pdf
   Contains screenshots demonstrating the main application functions, workflows and validation scenarios.

Detailed technical documentation is provided separately in P000467SE-report.pdf.


3. RELEASE NOTES

Version 1.0 – Final Project Release

The final release includes:

- Amazon Cognito user authentication.
- Administrator approval for new user access requests.
- Role-based application access.
- Food label image upload and information extraction.
- AI-assisted food labelling compliance analysis.
- FSANZ regulatory question-and-answer functionality.
- Pinecone-based regulatory retrieval.
- Amazon Bedrock-based AI response generation.
- Citation-supported regulatory responses.
- Usage and access-control functionality.
- React/TypeScript frontend.
- FastAPI backend.
- Amazon RDS PostgreSQL database.
- Amazon S3 and CloudFront frontend hosting.
- Amazon ECS/Fargate backend deployment.
- Docker-based backend packaging.
- AWS CodePipeline and CodeBuild CI/CD.
- Amazon CloudWatch logging and monitoring.

Final testing included backend automated testing, frontend functional testing, infrastructure testing, integration testing and user acceptance testing.

The backend automated test suite completed 230 tests successfully with 0 failures and 1 non-blocking warning.

The validated regulatory jurisdiction for this release is FSANZ. Other jurisdictions require separate regulatory data, retrieval configuration, compliance logic and validation before being enabled.


4. INSTALLATION AND RUNNING INSTRUCTIONS

The application contains separate frontend and backend components.

Detailed setup and deployment procedures are provided in the Development Guide within P000467SE-report.pdf.

4.1 Source Code

Extract:

P000467SE-source.zip

or clone the GitHub repository:

https://github.com/food-systems-collective/regulatory-compliance-assistant-new-repo


4.2 Backend

1. Navigate to the backend project directory.
2. Ensure Python 3.12 is installed.
3. Create and activate a Python virtual environment.
4. Install the required backend dependencies.
5. Configure the required environment variables.
6. Configure access to PostgreSQL, Amazon Cognito, Amazon Bedrock and Pinecone.
7. Start the FastAPI backend service.
8. Confirm that the required API endpoints are reachable.


4.3 Frontend

1. Navigate to the frontend project directory.
2. Ensure Node.js and npm are installed.
3. Install the frontend dependencies.
4. Configure the required frontend environment variables.
5. Configure the backend API endpoint and Amazon Cognito settings.
6. Start the Vite development server.
7. Open the local application URL displayed by the development server.


4.4 Docker and Cloud Deployment

The backend is packaged as a Docker container for deployment to Amazon ECS/Fargate.

The cloud deployment uses:

- Amazon ECR for backend container images.
- Amazon ECS/Fargate for backend execution.
- Amazon RDS PostgreSQL for application data.
- Amazon S3 and CloudFront for frontend hosting.
- Amazon Cognito for authentication.
- Amazon Bedrock for AI services.
- Pinecone for regulatory retrieval.
- AWS CodePipeline and CodeBuild for CI/CD.
- Amazon CloudWatch for logging and monitoring.

The final AWS deployment is located in the ap-southeast-2 region.

Refer to the Development Guide in P000467SE-report.pdf for detailed infrastructure and deployment instructions.


5. GITHUB REPOSITORY AND DEPLOYED APPLICATION

GitHub Repository:

https://github.com/food-systems-collective/regulatory-compliance-assistant-new-repo

The repository contains the final project source code and version-control history.

The application was deployed in the RMIT AWS project environment.

Access to the application may require an authorised account. New user access is controlled through the administrator approval workflow and Amazon Cognito authentication.


6. CREDENTIALS AND ACCESS INFORMATION

The application requires access to secured services and environment-specific configuration.

Required access may include:

- AWS project environment access.
- GitHub repository access.
- Amazon Cognito configuration.
- Amazon RDS database configuration.
- Amazon Bedrock permissions.
- Pinecone configuration and API access.
- AWS Secrets Manager access where applicable.

Passwords, API keys, tokens and other sensitive credentials are not included in this README or committed to the source code.

Required credentials and environment-specific secret values must be obtained securely from the authorised project owner, client representative or approved project administrator.

The accompanying data.txt file contains the required database and configuration handover information without exposing sensitive secret values.


7. CHANGE LOG

Version 1.0 – Final Project Release

Major changes delivered during the project include:

- Integrated the React frontend, FastAPI backend, PostgreSQL database, AI services and AWS infrastructure.
- Implemented Amazon Cognito authentication and administrator-controlled access approval.
- Added food label image upload and information extraction.
- Added AI-assisted FSANZ compliance checking.
- Added regulatory question-and-answer functionality.
- Integrated Amazon Bedrock and Pinecone.
- Added citation-supported regulatory responses.
- Implemented Docker-based backend deployment to Amazon ECS/Fargate.
- Deployed the frontend using Amazon S3 and CloudFront.
- Implemented CI/CD using AWS CodePipeline and CodeBuild.
- Integrated Amazon RDS PostgreSQL.
- Added application logging and monitoring through Amazon CloudWatch.
- Completed frontend, backend, AI, infrastructure, integration and user acceptance testing.
- Completed final documentation, test evidence and project handover material.

Sprint 5 was primarily used for documentation, testing documentation, final corrections and project close-out activities rather than major new feature development.


8. KNOWN LIMITATIONS AND HANDOVER NOTES

- The currently validated regulatory jurisdiction is FSANZ.
- Additional jurisdictions require separate regulatory data, retrieval configuration, compliance logic and validation.
- The current deployment is hosted within the RMIT AWS environment and is subject to RMIT account permissions and service restrictions.
- Migration to a client-owned AWS environment will require environment-specific configuration, IAM permissions and secret updates.
- The current deployment is designed for project-scale usage and may require additional scaling and high-availability configuration for larger production workloads.
- Sensitive credentials and API keys are not included in the submitted product package and must be transferred securely to authorised users.
- Pinecone requires valid configuration and access for regulatory retrieval functionality.
- Regulatory content should be reviewed and re-indexed when source regulations change.

For detailed architecture, setup, deployment, testing and handover guidance, refer to P000467SE-report.pdf and data.txt.


END OF README