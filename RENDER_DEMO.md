# GRADIENT — Free Render Demonstration

## Deployment type

This configuration deploys GRADIENT as a free Render web service.

It is intended for academic demonstration and temporary evaluation,
not for production use or storage of real student/recruiter information.

## Important: temporary storage

The current application uses:
- SQLite for its database.
- Local filesystem storage for uploaded PDF resumes.

Render Free web services use an ephemeral filesystem.

Therefore, the following can disappear when the service restarts,
redeploys, or spins down:
- Student and company registrations.
- Admin-created records and recruitment data.
- Applications, assessments and event records.
- Uploaded resumes and other locally stored files.

Do not upload real personal information or rely on this deployment
to preserve any data.

The ALLOW_EPHEMERAL_STORAGE=1 environment variable in render.yaml
is an explicit acknowledgement of this limitation. The application
refuses production startup without that acknowledgement.

## Deploy

1. Push the project to GitHub.
2. Sign in to Render.
3. Choose New > Blueprint.
4. Connect the GitHub repository containing this project.
5. Select the repository and its main branch.
6. Render detects render.yaml.
7. Review the service configuration and select Apply.
8. Wait for the build and deployment to complete.
9. Open the generated onrender.com URL.
10. Verify /health and test the login page.

Render generates SECRET_KEY automatically through the Blueprint.

## Free service limitations

- The service spins down after 15 minutes without inbound traffic.
- The next visitor may wait approximately one minute for startup.
- Local database and uploaded files are not persistent.
- Free instance hours are limited.
- Render may restart a free service.

## Before any real production launch

Do not simply remove the ephemeral-storage safeguard.

First implement:
1. A durable production database.
2. Persistent/private resume object storage.
3. A tested migration of existing data.
4. Backups and restoration procedures.
5. Production monitoring and security review.

Only then should the application be deployed as a persistent production service.
