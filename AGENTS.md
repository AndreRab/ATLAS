# ATLAS project instructions

Read the root README and check the working tree before changing the project.
Keep domain implementations in plugins and keep the framework packages
independent of concrete domains. Use the existing configuration, component
registries, and interfaces when extending the runtime.

Run the relevant unit and integration suites for backend changes. For frontend
changes also run the build and lint commands in the frontend README. Never
overwrite the local environment file or expose credentials.
