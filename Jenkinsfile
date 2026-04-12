pipeline {
  agent any

  environment {
    AWS_REGION   = 'us-east-1'
    ECR_REGISTRY = '943418192494.dkr.ecr.us-east-1.amazonaws.com'
    ECR_REPO     = 'preto-api'
    SLACK_CHANNEL = '#jenkins-build'
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 30, unit: 'MINUTES')
    ansiColor('xterm')
    timestamps()
  }

  stages {
    stage('Set Environment') {
      steps {
        script {
          def branch = env.GIT_BRANCH?.replaceAll(/^origin\//, '') ?: 'dev'
          if (branch == 'main' || branch == 'master') {
            env.DEPLOY_ENV       = 'production'
            env.ECS_CLUSTER      = 'preto-prod-cluster'
            env.ECS_SERVICE_API  = 'preto-prod-api'
            env.ECS_SERVICE_WORKER = 'preto-prod-worker'
            env.ECS_SERVICE_BEAT = 'preto-prod-beat'
            env.IMAGE_TAG        = "${BUILD_NUMBER}"
            env.IMAGE_TAG_LATEST = 'latest'
          } else {
            env.DEPLOY_ENV       = 'dev'
            env.ECS_CLUSTER      = 'preto-dev-cluster'
            env.ECS_SERVICE_API  = 'preto-dev-api'
            env.ECS_SERVICE_WORKER = 'preto-dev-worker'
            env.ECS_SERVICE_BEAT = 'preto-dev-beat'
            env.IMAGE_TAG        = "dev-${BUILD_NUMBER}"
            env.IMAGE_TAG_LATEST = 'dev-latest'
          }
          echo "Deploying to: ${env.DEPLOY_ENV} (cluster=${env.ECS_CLUSTER}, tag=${env.IMAGE_TAG})"
        }
      }
    }

    stage('Notify Start') {
      steps {
        slackSend(
          channel: env.SLACK_CHANNEL,
          tokenCredentialId: 'slack-jenkins',
          botUser: true,
          color: '#439FE0',
          message: ":rocket: *Build Started* — `preto-api` #${BUILD_NUMBER}\n" +
                   ">*Environment:* `${env.DEPLOY_ENV}`\n" +
                   ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                   ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                   ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                   ">*Build:* <${BUILD_URL}|View in Jenkins>"
        )
      }
    }

    stage('Lint & Typecheck') {
      steps {
        sh '''
          export PATH=$PATH:/var/lib/jenkins/.local/bin
          cd preto-api 2>/dev/null || true
          uv python install 3.12
          uv sync --extra dev --python 3.12
          uvx ruff check . || echo "Lint warnings (non-blocking)"
          uv run --with mypy mypy app --ignore-missing-imports || echo "Type check warnings (non-blocking)"
        '''
      }
    }

    stage('Test') {
      steps {
        sh '''
          export PATH=$PATH:/var/lib/jenkins/.local/bin

          # Start Postgres and Redis for integration tests
          docker run -d --name test-postgres-${BUILD_NUMBER} \
            -e POSTGRES_USER=preto \
            -e POSTGRES_PASSWORD=preto \
            -e POSTGRES_DB=preto_test \
            -p 5433:5432 \
            postgres:15-alpine

          docker run -d --name test-redis-${BUILD_NUMBER} \
            -p 6380:6379 \
            redis:7-alpine

          # Wait for services
          sleep 5

          cd preto-api 2>/dev/null || true
          uv python install 3.12

          export DATABASE_URL="postgresql+asyncpg://preto:preto@localhost:5433/preto_test"
          export REDIS_URL="redis://localhost:6380/0"
          export SECRET_KEY="test-secret-key-for-ci-only-32ch"
          export JWT_SECRET_KEY="test-jwt-secret-key-for-ci-32ch!"
          export AES_ENCRYPTION_KEY="test-aes-encryption-key-32chars!"

          uv sync --extra dev --python 3.12
          uv run --python 3.12 alembic upgrade head

          echo "=== Running all tests (unit + integration + health) ==="
          uv run --python 3.12 pytest \
            tests/unit/ tests/integration/ tests/test_health.py \
            -v --tb=short --timeout=60 \
            --cov-fail-under=70
        '''
      }
      post {
        always {
          sh '''
            docker rm -f test-postgres-${BUILD_NUMBER} test-redis-${BUILD_NUMBER} || true
          '''
        }
      }
    }

    stage('Build & Push ECR') {
      steps {
        sh '''
          aws ecr get-login-password --region $AWS_REGION | \
            docker login --username AWS --password-stdin $ECR_REGISTRY

          docker build -t $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG .
          docker push $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG

          docker tag $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG_LATEST
          docker push $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG_LATEST
        '''
      }
    }

    stage('Deploy ECS') {
      steps {
        sh '''
          for SERVICE in $ECS_SERVICE_API $ECS_SERVICE_WORKER $ECS_SERVICE_BEAT; do
            echo "Restarting $SERVICE ($DEPLOY_ENV)..."
            aws ecs update-service \
              --cluster $ECS_CLUSTER \
              --service $SERVICE \
              --force-new-deployment \
              --region $AWS_REGION \
              --query 'service.serviceName' \
              --output text
          done

          echo "Waiting for $ECS_SERVICE_API to stabilize..."
          aws ecs wait services-stable \
            --cluster $ECS_CLUSTER \
            --services $ECS_SERVICE_API \
            --region $AWS_REGION
        '''
      }
    }
  }

  post {
    success {
      slackSend(
        channel: env.SLACK_CHANNEL,
        tokenCredentialId: 'slack-jenkins',
        botUser: true,
        color: 'good',
        message: ":white_check_mark: *Build Succeeded* — `preto-api` #${BUILD_NUMBER}\n" +
                 ">*Environment:* `${env.DEPLOY_ENV}`\n" +
                 ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                 ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                 ">*Duration:* ${currentBuild.durationString.replace(' and counting', '')}\n" +
                 ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                 ">*Build:* <${BUILD_URL}|View in Jenkins>"
      )
    }
    failure {
      slackSend(
        channel: env.SLACK_CHANNEL,
        tokenCredentialId: 'slack-jenkins',
        botUser: true,
        color: 'danger',
        message: ":x: *Build Failed* — `preto-api` #${BUILD_NUMBER}\n" +
                 ">*Environment:* `${env.DEPLOY_ENV ?: 'unknown'}`\n" +
                 ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                 ">*Failed stage:* ${env.STAGE_NAME}\n" +
                 ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                 ">*Duration:* ${currentBuild.durationString.replace(' and counting', '')}\n" +
                 ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                 ">*Build:* <${BUILD_URL}console|View Console Log>"
      )
    }
    cleanup {
      sh 'docker image prune -f --filter "until=24h" || true'
    }
  }
}
