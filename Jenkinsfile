pipeline {
  agent any

  environment {
    AWS_REGION   = 'us-east-1'
    ECR_REGISTRY = '943418192494.dkr.ecr.us-east-1.amazonaws.com'
    ECR_REPO     = 'preto-api'
    ECS_CLUSTER  = 'preto-production'
    IMAGE_TAG    = "${BUILD_NUMBER}"
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 30, unit: 'MINUTES')
    ansiColor('xterm')
    timestamps()
  }

  stages {
    stage('Lint & Typecheck') {
      when { branch 'main' }
      steps {
        sh '''
          export PATH=$PATH:/var/lib/jenkins/.local/bin
          cd preto-api 2>/dev/null || true
          uv run ruff check .
          uv run mypy app --ignore-missing-imports
        '''
      }
    }

    stage('Test') {
      when { branch 'main' }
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
          DATABASE_URL="postgresql+asyncpg://preto:preto@localhost:5433/preto_test" \
          REDIS_URL="redis://localhost:6380/0" \
          uv run alembic upgrade head

          DATABASE_URL="postgresql+asyncpg://preto:preto@localhost:5433/preto_test" \
          REDIS_URL="redis://localhost:6380/0" \
          uv run pytest tests/ -v --tb=short -x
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
      when { branch 'main' }
      steps {
        sh '''
          aws ecr get-login-password --region $AWS_REGION | \
            docker login --username AWS --password-stdin $ECR_REGISTRY

          docker build -t $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG .
          docker push $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG

          docker tag $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG $ECR_REGISTRY/$ECR_REPO:latest
          docker push $ECR_REGISTRY/$ECR_REPO:latest
        '''
      }
    }

    stage('Deploy ECS') {
      when { branch 'main' }
      steps {
        sh '''
          for SERVICE in preto-prod-api preto-prod-worker preto-prod-beat; do
            echo "Restarting $SERVICE..."
            aws ecs update-service \
              --cluster $ECS_CLUSTER \
              --service $SERVICE \
              --force-new-deployment \
              --region $AWS_REGION \
              --query 'service.serviceName' \
              --output text
          done

          echo "Waiting for preto-prod-api to stabilize..."
          aws ecs wait services-stable \
            --cluster $ECS_CLUSTER \
            --services preto-prod-api \
            --region $AWS_REGION
        '''
      }
    }
  }

  post {
    success {
      echo "preto-api build #${BUILD_NUMBER} deployed successfully."
    }
    failure {
      echo "Build #${BUILD_NUMBER} failed. Check logs: ${BUILD_URL}console"
    }
    cleanup {
      sh 'docker image prune -f --filter "until=24h" || true'
    }
  }
}
