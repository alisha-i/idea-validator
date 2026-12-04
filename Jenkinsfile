// Guide §8.2 — delivery pipeline: runs after merge to main (SCM polling) and nightly (full evaluation).
// Any failing stage stops the pipeline: nothing is deployed.
pipeline {
  agent any
  triggers {
    pollSCM('H/2 * * * *')   // a GitHub webhook cannot reach Jenkins on a laptop
    cron('H 2 * * *')        // nightly evaluation
  }
  options { timestamps(); disableConcurrentBuilds(); timeout(time: 45, unit: 'MINUTES') }
  environment {
    REGISTRY = 'localhost:5001'
    KUBECONFIG = credentials('kubeconfig-idea-validator')   // Jenkins credential, never in the repo
  }
  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script { env.TAG = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim() }
        echo "Building ${env.TAG}"
      }
    }
    stage('Quick tests') {
      steps {
        sh '''
          python3 -m venv .ci && . .ci/bin/activate
          pip install -q -r requirements-dev.txt -r services/verdict/requirements.txt
          cd services/verdict && python -m pytest -q
        '''
      }
    }
    stage('Build + tag (commit SHA)') {
      steps { sh 'PUSH=0 ./scripts/build_images.sh $TAG' }
    }
    stage('Push') {
      steps { sh 'for i in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui; do docker push $REGISTRY/$i:$TAG; done' }
    }
    stage('Deploy to test cluster') {
      steps { sh './scripts/deploy.sh $TAG' }
    }
    stage('Smoke test') {
      steps { sh './scripts/smoke_test.sh' }
    }
    stage('Nightly evaluation') {
      when { triggeredBy 'TimerTrigger' }
      steps { sh './scripts/check_eval.sh $TAG' }   // fails the build on a regression vs eval/baseline_eval.json
    }
  }
  post {
    success { echo "Deployed ${env.TAG}" }
    failure { echo 'Pipeline failed, nothing promoted. Roll back with: kubectl -n idea-validator rollout undo deploy/<name>' }
  }
}
